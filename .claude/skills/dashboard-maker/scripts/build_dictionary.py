"""Build the searchable vocabulary while retaining each source card verbatim."""
import argparse
import json
import sys
from pathlib import Path

from htmldoc import atomic
from parts import ASSETS, catalog

OUTPUT = ASSETS.parent / "dictionary.json"

CONFUSABLE = [
    ("t-tabs", "t-layout", "탭은 한 페이지의 내용을 전환해요. 여러 페이지를 오가는 메뉴는 화면 배치에서 정해요."),
    ("t-crumb", "t-input", "브레드크럼·쪽 번호·단계 표시는 위치를 알려 줘요. 수량을 편집할 때는 숫자 입력을 써요."),
    ("t-crumb", "t-table", "상위 메뉴로 이동하려면 브레드크럼을, 표에서 다음 묶음의 행을 보려면 쪽 번호를 써요."),
    ("t-card", "t-kpi", "메모나 표까지 묶을 때는 카드, 값과 단위를 먼저 읽어야 할 때는 KPI 타일을 써요."),
    ("t-tooltip", "t-dropdown", "아이콘 이름은 툴팁에 적고, 선택 가능한 명령이나 링크는 팝오버에 넣어요."),
    ("dm-progress", "t-crumb", "파일 전송량은 완료 비율로, 신청 절차에서 현재 차례는 단계 표시로 읽어요."),
    ("t-sidebar", "p-sidebar", "옆에 놓인 메뉴 부품과 옆 메뉴를 포함한 전체 화면 틀을 구분해요."),
    ("t-filter", "t-table", "필터를 적용하면 결과 건수가 달라질 수 있어요. 열 정렬은 같은 결과의 나열 순서를 바꿔요."),
    ("t-gantt", "dm-activity-log", "기계가 멈춰 있던 기간은 상태 타임라인에, 정지 명령을 누른 시각은 활동 기록에 남겨요."),
    ("t-zoom", "t-trans", "기간을 좁혀 자세히 보는 건 데이터 범위 조작이에요. 화면을 여닫을 때 크기가 변하는 연출은 트랜지션이에요."),
]

# These are searchable parts of broader source cards, so link the exact preview too.
VARIANT_LINKS = {"t-line": [("trend", "line")], "t-bar": [("trend", "bar"), ("bar-rank", "rank-bar")],
                 "t-spark": [("kpi", "spark")], "t-stack": [("trend", "area")]}
ALIAS = {"t-kpi": ["KPI tile", "Statistic", "Stat"], "t-table": ["표", "Table"],
         "t-header": ["머리말"], "t-spc": ["SPC", "Shewhart chart"]}


def build(path):
    with path.open(encoding="utf-8-sig") as source:
        document = json.load(source)
    entries = {}
    for card in document["cards"]:
        term = card["id"]
        if term in entries:
            raise ValueError(f"원본 ID가 겹쳐요: {term}")
        entries[term] = {
            "id": term, "name": card["name"], "subtitle": card["subtitle"],
            "meaning": card["desc"].split(". ")[0].rstrip(".") + ".",
            "caution": card["trap"], "aliases": ALIAS.get(term, []),
            "sources": [{"file": path.name, "id": term, "card": card}],
            "parts": [], "confusable": [],
        }
    library = catalog()
    for kind in library.values():
        term = kind["term"]
        if term not in entries:
            if not term.startswith("dm-"):
                raise ValueError(f"부품에 연결할 원본 용어가 없어요: {term}")
            entries[term] = {"id": term, "name": kind["name"], "subtitle": kind["en"],
                             "meaning": kind["desc"].rstrip(".") + ".", "caution": "", "aliases": [],
                             "sources": [], "parts": [], "confusable": []}
        entry = entries[term]
        entry["parts"].append({"kind": kind["kind"], "name": kind["name"], "en": kind["en"],
                               "everyday": kind["everyday"],
                               "variants": [{"id": v["id"], "name": v["name"]} for v in kind["variants"]]})
    for term, links in VARIANT_LINKS.items():
        for kind, variant in links:
            definition = library[kind]
            item = next(v for v in definition["variants"] if v["id"] == variant)
            entries[term].setdefault("variant_links", []).append(
                {"kind": kind, "variant": variant, "name": item["name"]})
    for one, other, reason in CONFUSABLE:
        for term, opposite in ((one, other), (other, one)):
            entries[term]["confusable"].append(
                {"id": opposite, "name": entries[opposite]["name"], "reason": reason})
    return {
        "source_count": len(document["cards"]),
        "source_meta": [{"file": path.name, "meta": document["meta"]}],
        "entries": sorted(entries.values(), key=lambda entry: entry["id"]),
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    dictionary = build(args.input)
    atomic(args.output, json.dumps(dictionary, ensure_ascii=False, indent=2) + "\n")
    print(f"원본 {dictionary['source_count']}장 · 용어 {len(dictionary['entries'])}개 · {args.output}")


if __name__ == "__main__":
    main()
