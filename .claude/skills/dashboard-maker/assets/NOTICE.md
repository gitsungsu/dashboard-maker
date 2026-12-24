# 대시보드 용어 사전 출처

- `대시보드 용어 데이터.json`은 `대시보드 요소 도감.html`에서 가져온 150개 카드입니다. 원본 메타데이터의 날짜는 2026-12-16입니다.

`dictionary.json`의 `source_meta`에 원본 파일의 메타데이터를 보존합니다. 각 용어의 `sources`에서 파일명, 카드 ID와 원본 내용을 확인할 수 있습니다.


## 참고한 디자인과 편집 방식

- Damir Sokolovsky (@heydamir)의 [unslop](https://github.com/heydamir/unslop), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)의 디자인 및 한글 화면 규칙을 번역하고 줄이고 대시보드에 맞게 변경했습니다.
- [ppt-master](https://github.com/hugohe3/ppt-master), MIT의 브라우저 편집과 메모 흐름에서 아이디어를 참고했습니다. 코드는 복사하지 않았습니다.

## 내장 디자인 스킬 (`references/design/`)

- `pbakaus/impeccable` v4.13.16 (`cd6468b3fa292d0c1625ebf275e0221d14858b77`), Apache License 2.0 (`references/design/impeccable/LICENSE`, `references/design/impeccable/NOTICE.md` — `ehmo/platform-design-skills` MIT 포함).
- `skystarmedia/hallmark-skill` v2.0.0 (`7da0d4a436552d38b9b5af9a69e2abb2f757b3d3`), MIT License (`references/design/hallmark/LICENSE`).
- `heydamir/unslop` (`7b01aa91a3f0074dadc00d6d4b3d098ab12dcbfd`), CC BY 4.0 (`references/design/unslop/LICENSE`).

## 한 페이지 설명서 (`docs/explainer.html`)

- [Archify](https://github.com/tt-a1i/archify), Apache License 2.0. Copyright (c) 2026 tt-a1i (Archify), Copyright (c) 2025 Cocoon AI. 이 도구로 만든 파일이라 실행 코드와 화면 틀이 들어 있습니다. 고지 원문은 파일 안의 `archify-software-notices`에 있습니다.
- 글꼴 [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono)와 [Excalifont](https://github.com/excalidraw/excalifont), SIL Open Font License 1.1.

## 공개 데이터 시안 모음 출처 (`assets/examples/`)

Vega 수록 6종 기준 커밋: `vega/vega-datasets@26a83be04c055de257b9807d189a8ee409a14935`

- **온라인 소매 매출 (`retail`)**: UCI · D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), CC BY 4.0. 고객 식별자 제외, 2011년 1~11월 정상 거래 463,513행을 월별·시장별로 집계.
- **공유 자전거 수요 (`bikes`)**: UCI · H. Fanaee-T, [Bike Sharing Dataset](https://archive.ics.uci.edu/dataset/275/bike-sharing-dataset), CC BY 4.0. 2012년 일별 합계 사용.
- **미국 산업별 실업률 (`jobs`)**: 미국 BLS · CPS, [unemployment_across_industries](https://vega.github.io/vega-datasets/datasets/unemployment_across_industries/), 미국 정부 공개 자료.
- **아이오와 전력 생산 (`power`)**: 미국 EIA, [iowa_electricity](https://vega.github.io/vega-datasets/datasets/iowa_electricity/), 미국 정부 공개 자료.
- **시애틀 강수 기록 (`weather`)**: 미국 NOAA, [seattle_weather](https://vega.github.io/vega-datasets/datasets/seattle_weather/), 미국 정부 공개 자료.
- **한국과 세계의 기대수명 (`korea`)**: Gapminder, [gapminder](https://vega.github.io/vega-datasets/datasets/gapminder/), CC BY 4.0.
- **지구 평균기온 편차 (`climate`)**: NASA GISS, [global_temp](https://vega.github.io/vega-datasets/datasets/global_temp/), 미국 정부 공개 자료.
- **팔머 펭귄 관측 (`penguins`)**: Gorman · Palmer LTER, [penguins](https://vega.github.io/vega-datasets/datasets/penguins/), CC0 1.0.

