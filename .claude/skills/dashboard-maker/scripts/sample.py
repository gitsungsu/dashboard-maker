
import sys
from pathlib import Path

from htmldoc import atomic, read
from parts import ASSETS, render


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    specs = [
        ("header", "rule", "머리말", "맨 위", "장비 상태 대시보드", "", [], "grid-column: span 4"),
        ("kpi", "basic", "KPI 카드 · 가동률", "윗줄 1번째", "가동률", "%", [87, 89, 92, 94], ""),
        ("kpi", "inline", "KPI 카드 · 운영 중", "윗줄 2번째", "운영 중", "대", [42, 43, 46, 47], ""),
        ("kpi", "basic", "KPI 카드 · 정지", "윗줄 3번째", "정지", "대", [6, 5, 4, 3], ""),
        ("kpi", "basic", "KPI 카드 · 이상", "윗줄 4번째", "이상", "건", [3, 1, 2, 2], ""),
        ("trend", "line", "추세 그래프 · 가동률", "가운데 왼쪽", "시간별 가동률", "%", [("06시", 83), ("07시", 91), ("08시", None), ("08시 20분", 93), ("08시 40분", 90), ("09시", 94)], "grid-column: span 3"),
        ("bar-rank", "rank-bar", "가로 막대 그래프 · 정지 시간", "가운데 오른쪽", "구역별 정지 시간", "분", [("가 구역", 24), ("나 구역", 44), ("다 구역", 32)], ""),
        ("table", "plain", "표 · 구역별 장비", "아랫줄 왼쪽", "구역별 가동 장비", "대", [("가 구역", 16), ("나 구역", 15), ("다 구역", 16)], "grid-column: span 2"),
        ("alert-list", "comfort", "알림 목록 · 최근 알림", "아랫줄 오른쪽", "최근 알림", "건", [("점검 예정", 2), ("온도 확인", 1)], "grid-column: span 2"),
        ("table", "striped", "표 · 점검 일정", "맨 아래 왼쪽", "장비별 남은 점검 일수", "일", [("냉각기", 2), ("공기 압축기", 5)], "grid-column: span 2"),
        ("alert-list", "compact", "알림 목록 · 확인 완료", "맨 아래 오른쪽", "오늘 확인한 알림", "건", [("압력 확인", 3), ("전원 확인", 2)], "grid-column: span 2"),
    ]
    extra = [
        ("date-range", "presets", "날짜 범위 선택기", "제목 아래 왼쪽", {"title": "조회 기간"}, {}, "grid-column: span 2"),
        ("filter-bar", "controls", "필터 바", "제목 아래 오른쪽", {"title": "조회 조건"}, {}, "grid-column: span 2"),
        ("section-title", "context", "구역 제목", "상세 현황 위", {"title": "구역별 상세 현황", "description": "가동 장비와 점검 일정을 확인해요"}, {}, "grid-column: span 4"),
        ("progress", "progress-bar", "진행 바 · 점검 목표", "맨 아래 왼쪽", {"title": "오늘 점검 완료"}, {"value": 14, "target": 20, "unit": "대"}, ""),
        ("activity-log", "log-time", "활동 기록 · 정비", "맨 아래 가운데", {"title": "최근 정비 기록"},
         {"rows": [{"label": "냉각기 점검", "value": "08:10", "detail": "가 구역"},
                   {"label": "압축기 재가동", "value": "08:45", "detail": "나 구역"}]}, ""),
    ]
    fragments = []
    for index, (kind, variant, name, slot, title, unit, series, style) in enumerate(specs, 1):
        fields = {"title": title, "asof": f"가짜 데이터 · 단위 {unit or '항목별 표시'} · 12월 16일 09:00 기준"}
        if kind == "kpi":
            delta = series[-1] - series[-2]
            fields.update(value=series[-1], unit=unit, delta=f"직전보다 {delta:+d}{unit}")
        values = {"unit": unit, "series": [{"label": item[0], "value": item[1]}
                                           if isinstance(item, tuple) else item for item in series]}
        fragments.append(render(kind, variant, part_id=f"p{index}", name=name, slot=slot,
                                style=style, fields=fields, values=values))
    extras = {}
    for index, (kind, variant, name, slot, fields, values, style) in enumerate(extra, len(specs) + 1):
        extras[kind] = render(kind, variant, part_id=f"p{index}", name=name, slot=slot,
                              style=style, fields=fields, values=values)
    fragments[1:1] = [extras["date-range"], extras["filter-bar"]]
    fragments[9:9] = [extras["section-title"]]
    fragments[-1:-1] = [extras["progress"], extras["activity-log"]]
    layout = """body { margin: 0; background: var(--dm-bg); }
main { max-width: 1200px; margin: auto; padding: 24px; display: grid; gap: 16px; grid-template-columns: repeat(4,minmax(0,1fr)); }
@media (max-width: 720px) { main { padding: 12px; grid-template-columns: minmax(0,1fr); } main > [data-part-id] { grid-column: auto !important; } }
"""
    html = ('<!doctype html>\n<html lang="ko">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '<title>장비 상태 대시보드</title>\n<style id="dm-parts-css">\n'
            + read(ASSETS / "parts.css") + "</style>\n<style>\n" + layout
            + "</style>\n</head>\n<body>\n<main>\n" + "\n".join(fragments)
            + "\n</main>\n</body>\n</html>\n")
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ASSETS.parent / "sample" / "draft.html"
    atomic(output, html)
    print(output)


if __name__ == "__main__":
    main()
