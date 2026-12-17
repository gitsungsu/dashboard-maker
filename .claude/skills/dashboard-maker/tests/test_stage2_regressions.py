import pytest

import part_charts
import part_data
import terms


EVERYDAY = """
김치찌개 레시피 알려줘
계란찜 안 터지게 익히는 법 알려주세요
초콜릿 쿠키가 자꾸 딱딱해져요
바나나 껍질은 어디에 버려요
된장국에 애호박을 넣어도 될까요
두부를 얼려도 괜찮나요
이불에 묻은 커피 얼룩 빼고 싶어요
겨울 코트 드라이클리닝 비용이 궁금해요
고양이가 새벽마다 울어서 잠을 못 자요
햄스터한테 사과를 조금 줘도 되나요
오래된 운동화 냄새 어떻게 없애요
가죽 가방에 생긴 흠집 복원해 주세요
싱크대 배수구 냄새가 너무 심해요
화분 흙에서 날파리가 나와요
아이가 장난감을 삼킨 것 같아요
아기 양말 세탁기에 빨아도 되나요
부산에서 일출 보기 좋은 해변 추천해줘
제주도에서 귤 따는 체험 예약하고 싶어요
포르투갈에서 전원 어댑터가 필요할까요
여권을 잃어버려서 어떻게 해야 해요
축가로 부를 만한 노래 골라 줘요
동생 결혼식에 어떤 신발을 신을까요
주말에 비 오면 소풍을 취소해야 하나요
가을 소풍 도시락 메뉴 추천해주세요
목이 뻐근한데 베개를 바꿀까요
테니스 라켓 그립이 자꾸 미끄러워요
초등학생이 읽을 만한 추리소설 추천해요
피아노 왼손 운지법을 가르쳐주세요
한라산에 아이젠을 가져가야 하나요
캠핑장에서 숯불을 어떻게 끄나요
택배로 부친 도자기가 깨졌어요
일본어로 식당 예약하는 법 말해주세요
""".strip().splitlines()


@pytest.mark.parametrize("query", EVERYDAY)
def test_unrelated_everyday_sentences(query):
    for parts_only in (False, True):
        assert all(result.get("match") == "비슷한 것"
                   for result in terms.find(query, parts_only=parts_only))


@pytest.mark.parametrize("mode", ["hist-wide", "hist-fine"])
def test_histogram_reports_missing(mode):
    assert "값 없음 2개" in part_charts.distribution({"series": [None, 2, None]}, mode)
    assert "값 없음 1개" in part_charts.distribution({"series": [None]}, mode)


@pytest.mark.parametrize("mode", ["timeline-bars", "timeline-list"])
def test_timeline_reports_missing(mode):
    assert "값 없음 2개" in part_data.timeline({"events": [
        {"start": 1, "end": 2}, {"start": 2}, {"end": 3}]}, mode)
    assert "값 없음 1개" in part_data.timeline({"events": [{}]}, mode)

