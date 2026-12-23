# dashboard-maker

[![설치 확인](https://github.com/gitsungsu/dashboard-maker/actions/workflows/install-check.yml/badge.svg)](https://github.com/gitsungsu/dashboard-maker/actions/workflows/install-check.yml)

한국어로 대시보드 시안을 만들고, 화면에서 부품을 클릭해 바꾸는 Claude Code 스킬입니다.

![편집기에서 부품을 고르고 바꾸는 모습](docs/images/editor-demo.gif)

시안 3개를 나란히 보고 하나를 고른 뒤, 부품을 누르면 그 부품만 바뀝니다. 고른 부품 밖이 한 글자라도 바뀌면 적용하지 않고 되돌립니다. 마지막에는 확정한 시안과 설계서를 남깁니다.

그림으로 보는 한 페이지 설명서는 [docs/explainer.html](docs/explainer.html)입니다. GitHub에서는 코드로 보이므로 내려받아 브라우저로 여세요.

![데스크톱 라이트 모드 시안](docs/images/sample-desktop-light.png)

<p align="center">
  <img src="docs/images/sample-mobile-dark.png" alt="휴대폰 폭 다크 모드 시안" width="300">
</p>

## 왜 만들었나

부품 이름과 위치를 말로 설명하기 어려워서, 엉뚱한 곳이 수정되는 일이 잦았습니다. 그래서 이 스킬은 대상을 말이 아니라 **클릭으로** 정하게 했습니다.

- 부품에 마우스를 올리면 한국어 이름과 위치가 보입니다.
- 부품을 누르면 이름, 종류, 자리, 바꿀 수 있는 모양이 옆에 나옵니다.
- 수정 뒤에는 고른 부품 밖이 그대로인지 자동으로 비교합니다.

## 할 수 있는 것

| 이렇게 말하면 | 이런 일을 합니다 |
|---|---|
| "장비 상태 대시보드 시안 만들어줘" | 필요한 것만 묻고 시안 3개를 비교 화면으로 보여 줍니다 |
| "2번으로" | 고른 시안으로 넘어갑니다. 고르기 전에는 멈춰 있습니다 |
| "에디터 켜줘" | 기존 화면의 추천 시안을 보고 마음에 드는 부품을 섞습니다 |
| "메모 적용해줘" | 메모를 단 부품만 고칩니다 |
| "다음 달 자료로 바꿔줘" | 달라지는 점을 먼저 보여 주고, 확인받은 뒤 숫자만 바꿉니다 |
| "움직이는 HTML로 내보내줘" | 인터넷 없이 필터가 움직이는 파일 하나를 만듭니다 |
| "확정해줘", "설계서 뽑아줘" | 확정 시안과 설계서를 남깁니다 |

## 기존 화면에서 시안 섞기

![장비 상태 화면 오른쪽에 열린 추천 시안 세 개](docs/images/editor-ideas.png)

에디터를 열면 실제 데이터(값·단위·시간축·목표·결측 개수)를 분석해 배치와 부품 종류를 함께 추천합니다. 에이전트가 검토한 제안이 없으면 화면에서 읽은 데이터로 `데이터 기반 시안`을 자동 구성합니다. 추천을 접고 바로 편집할 수도 있습니다.

1. 추천 시안을 열고 유지할 부품의 **+** 를 누릅니다.
2. 다른 시안으로 바꾸면 같은 구역에서 고른 순서와 폭이 유지됩니다. 예를 들어 최근 알림을 고정한 뒤, 추세 분석에서 가동률 그래프를 크게 볼 수 있습니다.
3. 이 스킬로 만든 시안에서는 원본과 비교한 뒤 **이 배치 적용**을 누릅니다. 한 번에 실행 취소할 수 있습니다. 일반 HTML과 앱에서는 **메모 초안 만들기**를 누르고 요청을 검토합니다. 원본은 그대로 유지됩니다.

[데이터 분석 패널 보기](docs/images/editor-data.png) · [시안 믹스 화면 보기](docs/images/editor-mix.png) · [추천 시안 준비 방법](.claude/skills/dashboard-maker/references/editor-ideas.md)

## Dashboard Studio Pro (v5 · 4단계)

새로고침 없는 실시간 편집(`applyLiveSync`), 하단 **원본 표 패널**과 행 강조(`trace`), **움직이는 필터**(`connect`/`view`), **자료 교체**(`project.py refresh`), **움직이는 HTML 내보내기**(`export.py`), **받은 자료 표시**(`given`), **근거 있는 질문 자동 계산**(`questions.py` + `근거 보기`), **추천 문구 숫자 검증과 `{라벨}` 템플릿**, **설계서 검증 사례(`cases`)**, **큰 숫자 천 단위 쉼표·`억`/`조` 축 눈금**, 원본 표 칸 기반 **가정 실험**, 데이터·화면 일관성 검증을 모두 갖춘 로컬 오프라인 스튜디오입니다.

| 스튜디오 작업 막대 · 격자 가이드 · 미니 툴바 | 32종 시각 부품 창고 |
|---|---|
| ![Dashboard Studio Pro 작업 막대와 격자 가이드](docs/images/editor-workbench.png) | ![32종 시각 부품 창고 모달](docs/images/editor-library.png) |

| 시안 믹스 · 나란히 비교 | 이중 엔진 품질 검사 · 자동 보정 |
|---|---|
| ![시안 믹스 원본·새 조합 나란히 비교](docs/images/editor-mix-split.png) | ![실시간 품질 검사 모달](docs/images/editor-audit.png) |

- **새로고침 없는 실시간 동기화 (`applyLiveSync`)**: 모양·글자·데이터·테마·배치·실행 취소를 페이지 깜빡임 없이 반영하고, 캔버스와 패널을 한 틱에 원자적으로 갱신합니다.
- **상단 작업 막대 (`.workbench-bar`)**: 실시간 품질 상태 배지(`품질 통과` / `수정 N · 확인 M`), 뷰포트 전환(`데스크톱` / `태블릿 768` / `모바일 390`), 색상(`자동`/`밝게`/`어둡게`), `격자` 가이드, 실행 취소·단계 카운터, `+ 부품`, `설계서`, `찾기`(`Ctrl+K`), `시안 믹스`.
- **캔버스 직접 조작**: 선택 부품의 floating 미니 툴바, 오른쪽 모서리 열 폭 리사이즈 핸들, 글자 더블클릭 인라인 편집, `Shift+클릭` 다중 선택 일괄 편집 바(`POST /api/batch`).
- **구조화 데이터 편집기 (`set_data`)**: `single`·`series`·`rows`·`points`·`events` 데이터를 표에서 바로 수정하고 실시간 SVG/표를 다시 그립니다.
- **이중 엔진 품질 검사 & 1클릭 자동 보정 (`autofix`)**: 정적(`check.py`) + 실시간 브라우저(`render_checks.js`) 검사를 통합하고, 이모지 제거·`min-height` 4px 스냅·충돌 강조색 복원을 한 번에 보정합니다.
- **시안 믹스 2.0 & 6종 WCAG 테마**: **나란히 비교**(원본 vs 새 조합)와 `태블릿 768px`/`휴대폰 390px` 미리보기, 6종 분위기 팔레트(`cool`·`warm`·`ink`·`forest`·`slate`·`plum`)와 3종 간격 전환을 지원합니다.
- **설계서·내보내기**: 변경 요약(단계·추가·삭제), 마크다운 복사, `설계서.md` 다운로드, 편집기 코드가 없는 **깨끗한 HTML**, 필터가 오프라인(`file://`)으로 움직이는 **움직이는 HTML**(`export.py`, 최대 36개 상태·5MB) 다운로드를 지원합니다.
- 단축키: `Ctrl+K`(빠른 찾기), `Ctrl+Z`/`Ctrl+Y`(실행 취소/다시 실행), `Ctrl+Enter`(메모 저장), `Shift+클릭`(다중 선택), 더블클릭(인라인 글자 편집).

## 원본 표에서 계산하는 시안

CSV나 엑셀에서 복사한 표를 한 번 넣으면 지표, 그래프, 표의 숫자를 거기서 계산합니다. 측정값 한 칸을 고치면 연결된 부품이 모두 바뀌고, 실행 취소는 한 번입니다. 설계서에는 계산식과 원본 표가 들어갑니다. 수율은 계산에 `"blank": "pair"`를 적으면 검사 수와 양품 수가 모두 있는 행만 계산합니다. 표를 만드는 방법은 [계획과 배치](.claude/skills/dashboard-maker/references/layouts.md)에 있습니다. DB나 API에는 연결하지 않습니다.

## 내장 디자인 스킬

[references/design/](.claude/skills/dashboard-maker/references/design/) 아래에 세 디자인 스킬의 원문과 라이선스를 함께 내장했습니다. 참고할 때도 `dashboard-maker`의 한글 우선·범위 제한 편집·오프라인 검증 규칙이 항상 우선합니다.

- **impeccable** (`pbakaus/impeccable`, Apache 2.0) — 레이아웃·타이포·시각 밀도·감사·폴리시 참고 (외부 CLI 미내장, 검증은 `check.py`와 Playwright 사용)
- **unslop** (`heydamir/unslop`, CC BY 4.0) — 원본 품질 원칙 참고 (요약본: `references/unslop.md`)
- **hallmark** (`skystarmedia/hallmark-skill`, MIT) — 새 시안의 미적 방향성과 AI 기본 템플릿 회피 기준 참고

## 공개 데이터 시안 모음 (8종 · 24개)

![공개 데이터 8종과 24개 대시보드 시안 모음](docs/images/examples-collection.png)

[시안 모음 열기 (.claude/skills/dashboard-maker/assets/examples/index.html)](.claude/skills/dashboard-maker/assets/examples/index.html)

| 주제 | 출처 | 라이선스 |
|---|---|---|
| 온라인 소매 매출 (`retail`) | UCI · D. Chen | CC BY 4.0 |
| 공유 자전거 수요 (`bikes`) | UCI · H. Fanaee-T | CC BY 4.0 |
| 미국 산업별 실업률 (`jobs`) | 미국 BLS · CPS (Vega) | 미국 정부 공개 자료 |
| 아이오와 전력 생산 (`power`) | 미국 EIA (Vega) | 미국 정부 공개 자료 |
| 시애틀 강수 기록 (`weather`) | 미국 NOAA (Vega) | 미국 정부 공개 자료 |
| 한국과 세계의 기대수명 (`korea`) | Gapminder (Vega) | CC BY 4.0 |
| 지구 평균기온 편차 (`climate`) | NASA GISS (Vega) | 미국 정부 공개 자료 |
| 팔머 펭귄 관측 (`penguins`) | Gorman · Palmer LTER (Vega) | CC0 1.0 |

**구성**
- 부품 32종, 모양 66개 (숫자 카드, 추이 그래프, 표, 알림 목록, 관리도, 파레토 등)
- 용어 사전 150개. "동그란 그래프"처럼 쉬운 말로 찾을 수 있습니다.
- 품질 자동 검사: 이모지, 그라데이션 글자, 어긋난 간격, 대비 부족, 390px 넘침 등을 찾습니다.
- 설계서: 다른 AI가 같은 배치를 다시 만들 수 있을 만큼 부품마다 자세히 적습니다.

## 설치

이 저장소의 `.claude/skills/dashboard-maker` 폴더를 작업할 프로젝트의 `.claude/skills/`에 복사합니다.

```
내-프로젝트/
└── .claude/
    └── skills/
        └── dashboard-maker/   ← 이 폴더를 복사
```

Python 3.12로 시험했습니다. 편집기는 표준 라이브러리로 동작하고, 브라우저 검사와 "임의 화면" 기능만 Playwright를 씁니다.

## 사용 예

```powershell
python ".claude/skills/dashboard-maker/scripts/project.py" new "장비 상태"
python ".claude/skills/dashboard-maker/scripts/project.py" build "대시보드 시안/장비 상태/계획.json"
python ".claude/skills/dashboard-maker/scripts/project.py" compare --open
python ".claude/skills/dashboard-maker/scripts/project.py" choose 2
python ".claude/skills/dashboard-maker/scripts/editor.py" open "대시보드 시안/장비 상태/시안.html" --daemon
```

결과는 작업 폴더의 `대시보드 시안/` 아래에 저장됩니다.

## 비교 화면

| 데스크톱 · 라이트 | 휴대폰 · 다크 |
|---|---|
| ![데스크톱 라이트](docs/images/sample-desktop-light.png) | ![휴대폰 다크](docs/images/sample-mobile-dark.png) |

## 확인

```powershell
python -m pytest .claude/skills/dashboard-maker/tests
```

GitHub에는 용어 데이터 원본 파일을 올리지 않았습니다. 그래서 그 파일을 비교하는 테스트 1개는 건너뜁니다. 현재 저장소 기준 611개가 통과하고 4개는 건너뜁니다(요소 도감 원본 1개, 용어 데이터 원본 1개, React 19/Vite 픽스처 2개).

## 출처

- [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (@heydamir), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 화면 디자인과 한글 화면 규칙을 가져와 줄이고 대시보드에 맞게 바꿨으며 원문을 `references/design/unslop/`에 함께 수록했습니다.
- [impeccable](https://github.com/pbakaus/impeccable) v4.13.16, Apache License 2.0. `references/design/impeccable/`에 수록했습니다(`ehmo/platform-design-skills` MIT 고지 포함).
- [hallmark-skill](https://github.com/skystarmedia/hallmark-skill) v2.0.0, MIT License. `references/design/hallmark/`에 수록했습니다.
- [ppt-master](https://github.com/hugohe3/ppt-master), MIT. 브라우저 편집과 메모 흐름을 참고했습니다. 코드는 가져오지 않았습니다.
- 공개 데이터 8종: UCI Online Retail / Bike Sharing, [vega-datasets](https://github.com/vega/vega-datasets) 6종.

자세한 커밋·라이선스·집계 방식은 [NOTICE.md](.claude/skills/dashboard-maker/assets/NOTICE.md)를 보세요.

## 라이선스

직접 만든 코드와 문서는 [MIT License](LICENSE)입니다. 아래 자료는 MIT가 아니라 각자의 라이선스를 따릅니다. 이 스킬을 복사하거나 고쳐서 배포할 때는 해당 고지를 함께 남겨 주세요.

| 자료 | 위치 | 라이선스 |
|---|---|---|
| impeccable | `references/design/impeccable/` | Apache License 2.0 (일부 MIT 고지 포함) |
| hallmark | `references/design/hallmark/` | MIT |
| unslop 원문과 이를 줄인 문서 | `references/design/unslop/`, `references/unslop.md`, `references/cjk.md` | CC BY 4.0 |
| 공개 데이터 시안의 자료 | `assets/examples/` | 위 표의 주제별 라이선스 |
| 한 페이지 설명서에 들어간 Archify와 글꼴 | `docs/explainer.html` | Apache License 2.0, 글꼴(JetBrains Mono·Excalifont)은 SIL OFL 1.1 |

`references/`와 `assets/`는 `.claude/skills/dashboard-maker/` 아래에 있습니다.
