"""Stage 0 of docs/live-data-design.md: long series, stale comparison text, shared data, evidence."""
import copy
import json
import re

import pytest

import check
import editor
import part_charts as charts
import parts
from htmldoc import Document, atomic, edit, read
from test_browser import page, playwright
from test_editor import SAMPLE
from test_handoff_v4 import METRO1, RETAIL, make_server

EQUIPMENT = METRO1.parents[1] / "equipment" / "1.html"
DAYS = {"unit": "건", "series": [{"label": f"12월 {day}일", "value": day} for day in range(1, 31)]}


def data(source, part_id):
    doc = Document(source)
    return parts.data(doc, doc.parts[part_id])


def set_values(source, part_id, **changes):
    values = copy.deepcopy(data(source, part_id)[1])
    values.update(changes)
    return edit(source, "set_data", part_id, values=values)[0]


def rules(source, part_id=None):
    return [f["rule"] for f in check.static(source) if part_id in (None, f["part_id"])]


@pytest.mark.parametrize("mode", ["line", "area", "bar", "spc-line", "spc-points"])
def test_trend_keeps_the_latest_observation(mode):
    html = charts.trend(DAYS, mode)
    assert "<span>12월 1일</span><span>12월 30일</span>" in html
    assert "생략" not in html


def test_trend_drops_oldest_beyond_a_year_and_says_so():
    values = {"series": [{"label": str(i), "value": i} for i in range(400)]}
    html = charts.trend(values, "line")
    assert "<span>34</span><span>399</span>" in html
    assert "최근 366개 표시 · 이전 34개 생략" in html


def test_long_line_hides_dots_but_not_isolated_points():
    values = copy.deepcopy(DAYS)
    values["series"][9]["value"] = values["series"][11]["value"] = None
    assert charts.trend(values, "line").count("<circle") == 1
    assert charts.trend(values, "spc-points").count("<circle") == 28
    short = {"series": DAYS["series"][:12]}
    assert charts.trend(short, "line").count("<circle") == 12


def test_time_table_shows_latest_rows_with_original_numbers():
    html = parts.rows(DAYS, "table-numbered")
    assert "12월 30일" in html and "12월 18일" not in html
    assert "<td>19</td><th scope='row'>12월 19일" in html
    assert "최근 12개 표시 · 이전 18개 생략" in html


@pytest.mark.parametrize("labels", [[f"항목 {i}" for i in range(30)], [f"12월 {i}일" for i in range(30, 0, -1)]])
def test_other_tables_keep_source_order(labels):
    html = parts.rows({"series": [{"label": x, "value": 1} for x in labels]}, "table")
    assert labels[0] in html and labels[-1] not in html
    assert "12개 표시 · 나머지 18개 생략" in html


def test_stale_comparison_is_reported_until_reviewed():
    source = read(SAMPLE)
    changed = set_values(source, "p2", value=80)
    assert "stale" in rules(changed, "p2")
    assert "stale" not in rules(source)
    again = set_values(changed, "p2", value=81)
    assert "stale" in rules(again, "p2")
    kept, _ = edit(again, "set_field", "p2", field="delta", value=data(again, "p2")[0]["delta"])
    assert "stale" not in rules(kept, "p2")
    assert data(kept, "p2")[1]["value"] == 81
    fixed, _ = edit(again, "set_field", "p2", field="delta", value="직전보다 -11%")
    assert "stale" not in rules(fixed, "p2")


def test_restoring_the_value_clears_the_stale_mark():
    changed = set_values(read(SAMPLE), "p2", value=80)
    back = set_values(changed, "p2", value=94)
    assert "stale" not in rules(back, "p2")
    assert "delta_basis" not in data(back, "p2")[1]


def test_generated_target_text_follows_the_target():
    source = read(EQUIPMENT)
    if "delta" not in data(source, "main")[0]:
        source, _ = edit(source, "swap", "main", kind="kpi", variant="basic")
        source, _ = edit(source, "set_field", "main", field="delta", value="목표 85%")
    changed = set_values(source, "main", target=90)
    assert data(changed, "main")[0]["delta"] == "목표 90%"
    assert "stale" not in rules(changed, "main")
    assert "stale" not in rules(set_values(source, "main", value=70), "main")


def test_copies_of_one_dataset_must_agree():
    source, added = edit(read(RETAIL), "add", "feature", kind="table", variant="plain", data_from="feature")
    assert "shared" not in rules(source)
    series = copy.deepcopy(data(source, "feature")[1]["series"])
    series[0]["value"] = 999
    changed = set_values(source, "feature", series=series)
    assert "shared" in rules(changed, added["selected"])
    # A renamed copy is a different measure, as when a KPI card is duplicated as a starting point.
    renamed, _ = edit(changed, "set_field", added["selected"], field="title", value="다른 지표")
    assert "shared" not in rules(renamed)


def ideas(tmp_path, evidence):
    path = tmp_path / "시안.ideas.json"
    idea = {"name": "가장 컸던 달", "type": "time", "first": "feature", "why": "월별로 비교", "evidence": evidence}
    atomic(path, json.dumps([idea] * 3, ensure_ascii=False))
    return editor.read_ideas(path)[0]


def test_documented_evidence_list_is_read(tmp_path):
    loaded = ideas(tmp_path, [{"id": "feature", "op": "max", "requires": ["orderedTime", "sameUnit"]}])
    assert loaded["evidence"] == [{"op": "max", "id": "feature", "requires": ["orderedTime", "sameUnit"]}]
    assert "dropped" not in loaded


def test_unreadable_evidence_is_reported(tmp_path):
    loaded = ideas(tmp_path, [{"op": "max"}, {"op": "median"}, {"op": "min", "requires": ["causal"]}])
    assert [e["op"] for e in loaded["evidence"]] == ["max"]
    assert len(loaded["dropped"]) == 2 and "median" in loaded["dropped"][0]
    assert ideas(tmp_path, "최고")["dropped"]


def test_evidence_list_and_dropped_reason_in_browser(page, make_server):
    srv, path = make_server(read(RETAIL))
    base = {"type": "time", "first": "feature", "why": "월별로 비교"}
    atomic(path.with_suffix(".ideas.json"), json.dumps([
        {**base, "name": "읽히는 근거", "evidence": [{"id": "feature", "op": "max", "label": "11월"},
                                              {"id": "main", "op": "latest"}]},
        {**base, "name": "바뀐 근거", "evidence": [{"id": "feature", "op": "max", "label": "3월"}]},
        {**base, "name": "모르는 근거", "evidence": [{"op": "median"}]},
    ], ensure_ascii=False))
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    expect = playwright.expect
    cards = page.locator(".idea")
    expect(cards.nth(0)).to_contain_text("읽히는 근거")
    expect(cards.nth(1)).to_contain_text("재검토됨")
    expect(cards.nth(1)).not_to_contain_text("바뀐 근거")
    expect(cards.nth(2)).to_contain_text("median")


@pytest.mark.parametrize("action,text", [("그대로 두기", "직전보다 +2%"), ("문구 지우기", "")])
def test_audit_resolves_stale_comparison(page, make_server, action, text):
    srv, path = make_server(set_values(read(SAMPLE), "p2", value=80))
    page.set_viewport_size({"width": 1360, "height": 860})
    page.goto(srv.origin + "/?token=" + srv.token)
    page.locator(".data-pill").click()
    page.get_by_role("button", name=action).click()
    playwright.expect(page.locator(".audit-resolve")).to_have_count(0)
    saved = read(path)
    assert data(saved, "p2")[0]["delta"] == text
    assert "stale" not in rules(saved)
