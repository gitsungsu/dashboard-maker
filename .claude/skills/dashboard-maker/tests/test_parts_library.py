import json
import re

import pytest

import part_charts as charts
import parts
from htmldoc import Document, edit, read

CATALOG = parts.catalog()
VARIANTS = [(kind, v["id"]) for kind, meta in CATALOG.items() for v in meta["variants"]]
INJECTION = '아주 긴 장비 이름 ' * 16 + '<script id="oops">1</script> & "인용"'
REQUIRED = {"data-" + name for name in ("part-id", "part", "variant", "name", "slot", "values")}


def measurements(shape, raw):
    entries = [{"label": INJECTION, "value": v} for v in raw]
    return {
        "none": {},
        "series": {"series": entries},
        "single": {"series": entries, "target": 100},
        "rows": {"rows": [{**item, "detail": INJECTION, "segments": {"가동": item["value"], "점검": None}}
                          for item in entries]},
        "matrix": {"matrix": [raw] * len(raw)},
        "points": {"points": [{"x": v, "y": v} for v in raw], "x_unit": INJECTION},
        "events": {"events": [{"start": v, "end": v, "label": INJECTION} for v in raw]},
    }[shape] | {"unit": INJECTION}


@pytest.mark.parametrize("kind,variant", VARIANTS)
def test_every_variant_and_siblings(kind, variant):
    meta = CATALOG[kind]
    siblings = [v["id"] for v in meta["variants"]]
    fields = {field: INJECTION for sibling in siblings for field in parts.defaults(parts.template_for(kind, sibling))}
    fields["other"] = INJECTION
    for values in ({}, parts.example(meta), *(measurements(meta["shape"], raw) for raw in
                   ([], [10], [0, 0, 0], [10, 10, 10], [-10, -8, 0], [1e308, None, -1e308],
                    list(range(40)), [None, 3, None, 4, None]))):
        source = parts.render(kind, variant, part_id="selected", name=INJECTION, slot="윗줄",
                              style="min-height: 80px", fields=fields, values=values)
        doc = Document(source)
        root = doc.parts["selected"]
        assert [node for node in doc.nodes if node.parent is None] == [root]
        assert not root.start and root.end == len(source)
        assert REQUIRED <= root.attrs.keys()
        ids = [node.attrs["id"] for node in doc.nodes if "id" in node.attrs]
        assert len(set(ids)) == len(ids)
        assert "<script" not in source
        assert root.name == INJECTION
        assert not re.search(r'(?:nan|inf)\b', " ".join(
            node.attrs.get(attr, "") or "" for node in doc.nodes for attr in ("x", "y", "points", "height")))
        assert parts.data(doc, root) == (fields, values)

    for sibling in siblings:
        after, _ = edit(source, "swap", "selected", variant=sibling)
        back, _ = edit(after, "swap", "selected", variant=variant)
        assert back == source


def test_catalog_contract():
    assert len(CATALOG) == 32
    assert all(2 <= len(kind["variants"]) <= 5 and kind["term"] and kind["everyday"] for kind in CATALOG.values())
    for kind in CATALOG.values():
        for variant in kind["variants"]:
            assert variant["when"].endswith(("요", "요."))
            if warn := variant.get("warn"):
                alternative, _, sibling = warn["instead"].rpartition("/")
                assert any(v["id"] == sibling for v in CATALOG[alternative or kind["kind"]]["variants"])


def test_swaps_keep_draft_scope_and_reject_incompatible_data():
    values = {"unit": "대", "series": [10, None, -3]}
    good = parts.render("trend", "line", part_id="selected", name="설비", slot="2행",
                        values=values, fields={"title": "관측값", "extra": "그대로"})
    neighbor = parts.render("header", "rule", part_id="neighbor", name="헤더", slot="상단")
    source = f"<main>{good}{neighbor}</main>"
    for kind, variant in (("bar-rank", "rank-bar"), ("table", "plain"), ("trend", "line")):
        source, _ = edit(source, "swap", "selected", kind=kind, variant=variant)
        doc = Document(source)
        selected = doc.parts["selected"]
        assert selected.name == "설비" and selected.attrs["data-slot"] == "2행"
        assert parts.data(doc, selected)[1] == values
        assert selected.attrs["data-part"] == kind
        assert doc.fragment(doc.parts["neighbor"]) == neighbor
    assert source == f"<main>{good}{neighbor}</main>"
    with pytest.raises(ValueError, match="음수"):
        edit(source, "swap", "selected", kind="donut", variant="donut-total")
    with pytest.raises(ValueError, match="다른 모양의 데이터"):
        edit(source, "swap", "selected", kind="scatter", variant="scatter-points")

    values = {"value": 13, "target": 20, "unit": "대"}
    source = parts.render("kpi", "basic", part_id="n", name="현재 값", slot="윗줄", values=values)
    for kind, variant in (("bullet", "bullet-band"), ("progress", "progress-bar"), ("kpi", "basic")):
        source, _ = edit(source, "swap", "n", kind=kind, variant=variant)
        assert json.loads(Document(source).parts["n"].attrs["data-values"]) == values


def test_control_limits_and_gaps():
    assert charts.control_limits([]) == (None, None, None)
    assert charts.control_limits([5, None, 5]) == (None, 5, None)
    delta = 3 * 2 / 1.128
    assert charts.control_limits([2, 4, None, 100]) == pytest.approx(((106 / 3) + delta, 106 / 3, (106 / 3) - delta))
    assert charts.control_limits([3, 3, 3]) == pytest.approx((3, 3, 3))
    svg = charts.trend({"series": [3, 4, None, 5, 6]}, "line")
    assert svg.count('<polyline ') == 2 and svg.count('<circle ') == 4
    raw = charts.trend({"series": [None, 0, 4, -5]}, "bar")
    assert raw.count("<rect ") == 3 and "dm-zero" in raw


def test_distribution_and_ratios():
    assert charts.quartiles([1, 2, 3, 4]) == pytest.approx((1.75, 2.5, 3.25))
    assert charts.quartiles([-1e308, 0, 1e308]) == pytest.approx((-5e307, 0, 5e307))
    assert charts.histogram([0, 1, 2, 3, 4], 2) == [(0, 2, 2), (2, 4, 3)]
    assert charts.histogram([-3, -3], 6) == [(-3, -3, 2)]
    assert charts.stacked_totals([5, -3, None, 9, -1]) == (-4, 14)
    assert charts.percentages([1e308, 1e308, 0]) == [50, 50, 0]
    assert charts.pareto([("가", 1), ("나", 2), ("다", 5), ("라", None)]) == [
        ("다", 5, 62.5), ("나", 2, 87.5), ("가", 1, 100)]


def luminance(color):
    components = [int(color[i:i+2], 16) / 255 for i in (0, 2, 4)]
    linear = [(c / 12.92 if c <= .04045 else ((c + .055) / 1.055)**2.4) for c in components]
    return sum(a * b for a, b in zip(linear, (.2126, .7152, .0722)))


def test_text_contrast_light_and_dark():
    css = read(parts.ASSETS / "parts.css").replace("#fff,", "#ffffff,")
    colors = dict((token, (light, dark)) for token, light, dark in
                  re.findall(r"--dm-([\w-]+): light-dark\(#([0-9a-f]{6}),#([0-9a-f]{6})\)", css))
    for mode in range(2):
        for ink, surfaces in (("ink", ["bg", "surface", "neutral"]), ("muted", ["bg", "surface"]),
                              ("accent", ["surface"]), ("accent-ink", ["accent"])):
            for surface in surfaces:
                a, b = sorted(luminance(colors[token][mode]) for token in (ink, surface))
                assert (b + .05) / (a + .05) >= 4.5, (mode, ink, surface)



def test_stacked_shares_normalize_each_row_independently():
    values = {"rows": [{"label": "큰 값", "segments": {"가": 1e308, "나": 1e308}},
                       {"label": "작은 값", "segments": {"가": 1e-308, "나": 3e-308}}]}
    rendered = parts.render("stacked-bar", "stack-share", part_id="shares", name="비중",
                            slot="상단", values=values)
    assert "1. 가 50" in rendered and "2. 나 50" in rendered
    assert "1. 가 25" in rendered and "2. 나 75" in rendered


@pytest.mark.parametrize("mode", ["pareto-bars", "pareto-share", "rank-bar", "rank-dot"])
def test_horizontal_reports_missing_separately_from_omissions(mode):
    values = {"series": [{"label": str(i), "value": v} for i, v in enumerate([*range(9), None, None])]}
    rendered = charts.horizontal(values, mode)
    assert "나머지 1개 생략" in rendered
    assert "값 없음 2개" in rendered

    only_missing = {"series": [{"label": "미집계", "value": None}]}
    rendered = charts.horizontal(only_missing, mode)
    assert "값 없음 1개" in rendered
    assert "생략" not in rendered


def test_scatter_and_donut_count_only_known_values_in_overflow():
    points = [{"x": 1, "y": 1}] * 121 + [{"x": None, "y": 1}]
    scatter = charts.scatter({"points": points}, "scatter-points")
    assert "120개 표시 · 나머지 1개 생략" in scatter
    assert "값 없음 1개" in scatter

    values = {"series": [{"label": str(i), "value": v} for i, v in enumerate([1, 2, 3, 4, 5, None])]}
    donut = charts.donut(values, "donut-legend")
    assert "그 외 1개" in donut
    assert "값 없음 1개" in donut
