from collections import Counter

import parts
import terms


QUERIES = {
    "header": (
        "열자마자 무슨 페이지인지 맨 위에서 알려 줬으면 해요",
        "회사 이름하고 오늘 날짜가 첫 줄에 같이 있었으면 좋겠어요",
    ),
    "sidebar": (
        "왼편에 갈 수 있는 곳들을 세로로 쭉 놓고 싶어요",
        "본문 옆에 작업실마다 들어가는 문 같은 게 필요해요",
    ),
    "tabs": (
        "공책에 붙인 색인처럼 위에서 골라서 내용만 바꾸고 싶어요",
        "윗줄에서 오늘과 내일을 번갈아 눌러 볼래요",
    ),
    "breadcrumb": (
        "폴더 안으로 여러 번 들어왔는데 어디를 거쳐 왔는지 보고 싶어요",
        "홈에서 여기까지 밟아 온 순서를 제목 위에 작게 남겨 주세요",
    ),
    "filter-bar": (
        "서울에 있는 것 중 담당자가 나인 것만 골라 보고 싶어요",
        "목록 위에서 지역이랑 종류를 몇 개 고르면 해당되는 것만 남겨 줘요",
    ),
    "date-range": (
        "지난 월요일부터 어제까지 있었던 일만 볼래요",
        "달력에서 첫날이랑 마지막 날을 찍게 해 주세요",
    ),
    "search": (
        "이름 몇 글자만 쳐서 원하는 기계를 찾을 수 있나요",
        "돋보기 옆 빈 칸에 말 한마디 쓰면 찾아 줬으면 좋겠어요",
    ),
    "section-title": (
        "아래 묶음이 무슨 이야기인지 중간중간 소제목을 달아 주세요",
        "다음 덩어리가 시작되는 자리 위에 짧은 이름표를 놓고 싶어요",
    ),
    "kpi": (
        "오늘 들어온 돈 하나가 커다랗게 눈에 들어왔으면 해요",
        "작은 상자 하나에 지금 온도 숫자만 큼직하게 써 주세요",
    ),
    "kpi-strip": (
        "매출이랑 주문 수랑 손님 수를 위쪽 한 줄에서 나란히 볼래요",
        "서로 단위가 다른 중요한 숫자 서너 개를 한 띠에 올려 주세요",
    ),
    "progress": (
        "복사가 얼마나 끝났고 얼마나 남았는지 차오르는 줄로 보고 싶어요",
        "일곱 단계 중 어디까지 마쳤는지 한눈에 알 수 있나요",
    ),
    "gauge": (
        "자동차 속도계처럼 바늘이 지금 수치를 가리켰으면 해요",
        "반달 눈금에서 압력이 어느 쪽에 와 있나 보고 싶어요",
    ),
    "bullet": (
        "실제로 판 양이 약속한 선을 넘었나 가로로 짧게 보여 줘요",
        "막대 안에 목표 지점만 짧은 눈금으로 찍어 실적과 견주고 싶어요",
    ),
    "badge-status": (
        "기계 이름 오른편에 정상인지 멈췄는지 손톱만 하게 붙여 줘요",
        "승인된 건에는 글자 옆에 조그만 딱지를 달고 싶어요",
    ),
    "trend": (
        "한 달 동안 기온이 오르락내리락한 자취를 이어서 볼래요",
        "어제부터 오늘까지 값이 어떤 방향으로 바뀌었는지 그려 주세요",
    ),
    "bar-rank": (
        "많이 번 가게부터 긴 가로줄을 하나씩 놓아 주세요",
        "누가 더 큰지 길이로 겨루듯 위에서부터 줄을 세웠으면 해요",
    ),
    "stacked-bar": (
        "한 공장 막대 안에 주간분과 야간분을 이어 붙여 주세요",
        "지점마다 하나씩 기둥을 놓고 그 안을 품목별 색 띠로 채워 주세요",
    ),
    "donut": (
        "가운데가 뚫린 과자처럼 동그랗게 돌려서 몫을 보여 주세요",
        "한 판을 조각으로 잘라서 누가 얼마나 가져가는지 보고 싶어요",
    ),
    "heatmap": (
        "요일과 시간대를 바둑판에 놓고 많이 몰린 칸을 진하게 칠해 줘요",
        "격자 칸마다 숫자에 따라 색이 짙어지면 어디가 심한지 알겠어요",
    ),
    "scatter": (
        "키랑 몸무게가 같이 커지는지 사람마다 점 하나 찍어 봐요",
        "가로로 가격을 두고 세로로 품질을 둬서 물건마다 콕 표시해 줘요",
    ),
    "histogram": (
        "걸린 시간이 5분 단위로 각각 몇 건씩 있었는지 그려 주세요",
        "점수를 일정한 간격으로 잘라 어느 범위에 사람이 몰렸나 보고 싶어요",
    ),
    "control-chart": (
        "공장에서 잰 값이 허용하는 위아래 선을 벗어났는지 보고 싶어요",
        "평소 흔들리는 범위 바깥으로 튀어 나간 측정값을 찾고 싶어요",
    ),
    "state-timeline": (
        "근무 중 언제 장비가 돌고 쉬었는지 길쭉한 띠에 칠해 주세요",
        "멈춘 시각부터 다시 켜진 시각까지 걸린 시간이 눈에 보였으면 해요",
    ),
    "pareto": (
        "불량이 가장 많은 원인 몇 개를 없애면 전체의 얼마가 줄까요",
        "문제가 큰 것부터 더하다 보면 전체의 팔 할에 어디서 닿나요",
    ),
    "table": (
        "엑셀처럼 가로세로 칸을 만들어 물건 하나당 한 줄에 적어 줘요",
        "이름하고 가격하고 수량을 줄마다 같은 자리에 맞춰 나열해 주세요",
    ),
    "alert-list": (
        "지금 바로 챙겨야 할 이상 신호들을 한 군데 모아 보여 주세요",
        "확인이 필요한 경고를 여러 줄로 모으고 급한 것부터 보여 줘요",
    ),
    "activity-log": (
        "누가 언제 뭘 바꿨는지 최신 일부터 적어 두고 싶어요",
        "사람들이 했던 일을 시간 찍힌 일지처럼 읽고 싶어요",
    ),
    "rank-list": (
        "시상식 명단처럼 누가 첫째 둘째인지 번호와 이름으로 읽을래요",
        "길이를 그리지 말고 등수하고 이름을 위부터 써 주세요",
    ),
    "banner": (
        "오늘만 일찍 문 닫는다는 공지를 맨 위 가로 띠에 붙여 주세요",
        "모두에게 꼭 읽히게 본문 위를 가로질러 안내문을 띄울래요",
    ),
    "empty-state": (
        "처음 들어와 저장한 게 하나도 없을 때 뭘 하면 되는지 알려 주세요",
        "찾은 게 한 건도 없으면 텅 빈 자리에 할 일을 적어 줘요",
    ),
    "loading": (
        "자료가 도착하기 전 잠깐 회색 칸으로 모양만 잡아 줄 수 있나요",
        "기다리는 동안 채워질 자리가 흐릿한 그림자로 보였으면 해요",
    ),
    "error-state": (
        "불러오다 잘못됐을 때 이유를 알려 주고 한 번 더 해 보게 해 주세요",
        "연결이 끊겨 못 가져오면 다시 누를 수 있는 안내를 보여 줘요",
    ),
}


def test_unseen_everyday_queries():
    assert set(QUERIES) == set(parts.catalog())
    assert Counter(map(len, QUERIES.values())) == {2: 32}
    misses = []
    empty = 0
    for kind, queries in QUERIES.items():
        for query in queries:
            results = terms.find(query, limit=3, parts_only=True)
            kinds = {part["kind"] for result in results for part in result["parts"]}
            if kind not in kinds:
                misses.append((kind, query, sorted(kinds)))
                empty += not results
    hits = 64 - len(misses)
    print(f"Top 3: {hits}/64 ({hits / 64:.1%}), empty: {empty}")
    for kind, query, found in misses:
        print(f"{kind}: {query} → {', '.join(found) or '∅'}")
    assert hits >= 63


def test_word_forms_handle_endings_and_spacing():
    assert "나누" in set.intersection(*(terms.word_forms(word) for word in ("나누기", "나눈", "나눠")))
    assert "줄세우" in terms.compounds(["줄", "세운"]) & terms.word_forms("줄세우기")


def test_weak_results_and_unrelated_queries():
    for parts_only in (False, True):
        weak = terms.find("그래프 보기", parts_only=parts_only)
        assert 1 <= len(weak) <= 3
        assert all(result["match"] == "비슷한 것" for result in weak)
        assert not terms.find("ㅁㄴㅇㄹ", parts_only=parts_only)
        assert not terms.find("김치찌개 레시피", parts_only=parts_only)


def test_lone_dictionary_word_cannot_confirm_an_unrelated_sentence():
    for parts_only in (False, True):
        matches = terms.find("히스토그램 장미 향수 추천해주세요", parts_only=parts_only)
        assert all(result.get("match") == "비슷한 것" for result in matches)
        exact = terms.find("히스토그램", parts_only=parts_only)
        assert exact and "match" not in exact[0]
