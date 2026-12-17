# 한글 화면

Damir Sokolovsky (@heydamir)의 [unslop 한국어·일본어·중국어 안내](https://github.com/heydamir/unslop/blob/main/skills/unslop/references/cjk.md), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)을 바탕으로 한국어와 오프라인 시안에 맞게 번역하고 줄이고 변경했습니다.

- 화면의 언어를 `lang="ko"`로 지정합니다. 현재 PC에 있는 맑은 고딕이나 Apple SD Gothic Neo를 먼저 사용하고, 글꼴을 내려받지 않습니다.
- 본문은 기본 두께, 제목은 살짝 굵게, 강조할 숫자만 더 굵게 놓습니다. 기울임꼴 대신 크기나 색으로 차이를 줍니다.
- 본문 행간은 1.5~1.7배로 잡습니다. 작은 글자의 글자 사이는 벌리거나 조이지 않습니다.
- `word-break: keep-all`로 한글 단어를 통째로 넘깁니다. 긴 숫자나 주소는 `overflow-wrap: anywhere`로 화면 밖에 나가지 않게 합니다. 짧은 제목은 줄 길이가 고르게 보이게 합니다.
- 버튼과 제목은 “다시 시도”나 “구역별 가동 장비”처럼 짧게 적습니다. 안내 문장이 “요”나 “다”로 끝나면 마침표를 붙입니다.
- 좁은 화면에서 값, 단위, 이름이 뜻을 잃지 않는지 봅니다. 숫자는 자릿수 구분과 소수점 표기를 화면 안에서 통일합니다.
