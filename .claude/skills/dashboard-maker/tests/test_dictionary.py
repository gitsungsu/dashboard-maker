import json
from collections import Counter

import pytest

import build_dictionary
import parts
import terms
from htmldoc import read

ROOT = parts.ASSETS.parents[4]
SOURCE = ROOT / "대시보드 용어 데이터.json"


def test_dictionary_ships_each_source_card_once():
    output = json.loads(read(build_dictionary.OUTPUT))
    assert [item["file"] for item in output["source_meta"]] == [SOURCE.name]
    entries = [entry for entry in output["entries"] if entry["sources"]]
    assert len(entries) == output["source_count"] == 150
    assert len({entry["id"] for entry in entries}) == len(entries)
    for entry in entries:
        source, = entry["sources"]
        assert source["file"] == SOURCE.name
        assert source["id"] == source["card"]["id"] == entry["id"]
    assert all(kind["term"] in terms.by_id() for kind in parts.catalog().values())


def test_dictionary_matches_local_source():
    if not SOURCE.is_file():
        pytest.skip(f"Local source {SOURCE.name} is not included in the GitHub repository")
    output = json.loads(read(build_dictionary.OUTPUT))
    assert output == build_dictionary.build(SOURCE)
    original = json.loads(SOURCE.read_text(encoding="utf-8-sig"))["cards"]
    contained = [source["card"] for entry in output["entries"] for source in entry["sources"]]
    assert Counter(card["id"] for card in contained) == Counter(card["id"] for card in original)
    assert {card["id"]: card for card in contained} == {card["id"]: card for card in original}


@pytest.mark.parametrize("a,b", [(a, b) for a, b, _ in build_dictionary.CONFUSABLE])
def test_confusable_terms_remain_distinct(a, b):
    entries = terms.by_id()
    assert entries[a] is not entries[b]
    assert b in [link["id"] for link in entries[a]["confusable"]]
    assert a in [link["id"] for link in entries[b]["confusable"]]


@pytest.mark.parametrize("kind, phrase", [
    ("header", "화면 맨 위 제목"), ("sidebar", "옆에 메뉴"), ("tabs", "한 화면에서 탭으로 전환"),
    ("breadcrumb", "지금 어디에 있는지"), ("filter-bar", "조건으로 골라 보기"),
    ("date-range", "언제부터 언제까지"), ("search", "이름 넣고 찾기"),
    ("section-title", "아래 내용의 제목"), ("kpi", "위에 숫자 크게 있는 네모"),
    ("kpi-strip", "숫자 여러 개가 한 줄"), ("progress", "목표까지 채우는 막대"),
    ("gauge", "속도계처럼 생긴 그래프"), ("bullet", "막대에 목표 표시"),
    ("badge-status", "작은 상태 딱지"), ("trend", "시간 따라 오르내리는 그래프"),
    ("bar-rank", "가로로 긴 막대 그래프"), ("stacked-bar", "한 막대 안에 여러 조각"),
    ("donut", "동그란그래프"), ("heatmap", "색이 진한 격자"),
    ("scatter", "흩어진 점 그래프"), ("histogram", "숫자 구간별 빈도"),
    ("control-chart", "평소 범위 밖 이상값"), ("state-timeline", "시간대로 상태 보기"),
    ("pareto", "몇 가지가 대부분인지"), ("table", "줄과 칸으로 된 표"),
    ("alert-list", "최근 경고 목록"), ("activity-log", "누가 언제 무엇을 했는지"),
    ("rank-list", "숫자 큰 순서 목록"), ("banner", "화면 전체 공지 띠"),
    ("empty-state", "아직 등록한 게 없음"), ("loading", "로딩 중 회색 줄"),
    ("error-state", "불러오지 못했을 때"),
])
def test_everyday_lookup(kind, phrase):
    assert kind in [match["kind"] for match in terms.find(phrase)[0]["parts"]]


@pytest.mark.parametrize("query,expected", [
    ("STATistic", "t-kpi"), ("DataGrid", "t-table"), ("도넛차트를", "t-donut"),
    ("호버 카드", "t-tooltip"), ("breadcrumb가", "t-crumb"),
])
def test_index_matches_names_library_names_and_particles(query, expected):
    assert expected in {entry["id"] for entry in terms.find(query)}
