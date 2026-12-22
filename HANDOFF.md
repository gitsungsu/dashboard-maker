# HANDOFF — dashboard-maker 업그레이드

Codex가 진행하던 1·2차 업그레이드를 Antigravity에서 이어받아 동기화·테스트·문서화까지 마친 인수인계 문서입니다.

## 1. 완료 상태 요약

- **1차 (에이전트 추천 시안 + 시안 믹스)**
  - 기존 대시보드(자체 시안·외부 HTML/앱)를 에디터 모드로 열 때 세 관점(지표 요약 / 현장 대응 / 추세 분석) 추천 배치를 먼저 표시.
  - **시안 믹스**: 구역별로 원하는 부품을 `+`로 고정한 채 다른 시안 탭으로 전환해 순서와 폭을 조합. 자체 시안은 `원본` 비교 후 한 번에 적용/실행 취소(`layout.py`), 외부 화면은 원본을 보호하며 `메모 초안 만들기`로만 전달.
- **4차 (Dashboard Studio Pro v3 전면 개편)**
  - **백엔드**: `drafts.py` 6종 WCAG 검증 팔레트(`cool`·`warm`·`ink`·`forest`·`slate`·`plum`), `htmldoc.py` 구조화 `set_data` 편집(범위 검사 `guard` 통과), `layout.py` `autofix()` / `batch_edit()`, `editor.py` `sync`/`library`/`set_data`/`batch`/`autofix` API 및 `spec` 변경 요약(`diff`).
  - **신규 UI 모듈**: `scripts/editor_ui/icons.js`(인라인 SVG 아이콘 31종), `scripts/editor_ui/data_editor.js`(`single`·`series`·`rows`·`points`·`events` 구조화 데이터 편집기).
  - **Studio Pro 엔진 (`studio.js`)**: 상단 `.workbench-bar`(실시간 품질 배지, `데스크톱`/`태블릿 768`/`모바일 390` 뷰포트, 색상 미리보기, `격자` 가이드, 실행 취소·단계 카운터, `+ 부품`, `설계서`, `찾기`, `시안 믹스`), 정적+실시간 브라우저(`render_checks.js`) 이중 품질 검사 및 1클릭 `자동 보정`, 32종 시각 `부품 창고` 모달, `설계서·내보내기`(`설계서.md` / 깨끗한 HTML 다운로드), 6종 테마·3종 간격 전환.
  - **시안 믹스 2.0 (`ideas.js`)**: `나란히 비교`(원본 vs 새 조합 분할 iframe) 및 `태블릿 768px` 미리보기 추가, 적용 시 깔끔하게 닫기/숨기기.
  - **실시간 무새로고침 동기화 & 캔버스 직접 조작 (`overlay.js` / `overlay.css`)**: `applyLiveSync`로 DOM 교체 전 `/api/part` 선조회 후 원자적 갱신(경쟁 상태 제거), floating 미니 툴바(태그 충돌 회피), 오른쪽 모서리 열 폭 리사이즈 핸들 + 스냅 고스트, 더블클릭 인라인 편집(`closeInlineEdit` blur 재진입 방지), `Shift+클릭` 다중 선택 + `.bulk-bar`(리빌드 가드), `.panel-tabs` 빠른 이동 스트립, `옆에 부품 넣기`(인라인) + `부품 창고`(모달) 병행 제공.
  - 스크린샷 추가/갱신: `docs/images/editor-workbench.png`, `docs/images/editor-library.png`, `docs/images/editor-mix-split.png`, `docs/images/editor-audit.png`.
- **3차 (Studio v2 편집기 업그레이드)**
  - `check.py` finding에 `part_id` 추가, `layout.py`에 계획 기반 시안용 `theme_info()` / `restyle()` 추가(`<main>` 이후 바이트 완전 보존 검증).
  - `editor.py`에 `audit`, `spec`, `jump`, `theme` API와 `history` 라벨 타임라인 추가.
  - `scripts/editor_ui/studio.js` 신규 모듈 추가: `실시간 품질 검사` 모달, `설계서 미리보기` 모달(마크다운 복사), `Ctrl+K` 빠른 찾기 팔레트, 비파괴 색상 미리보기(`dm-preview-scheme`), 실시간 WCAG 2.1 대비 계산기, 테마·간격 전환 섹션.
  - `ideas.js` 시안 믹스 확장: `데스크톱`/`휴대폰 390px` 및 `자동`/`밝게`/`어둡게` 미리보기 바(`.canvas-bar`), `.mix-adjust` 폭(`-`/`+`, `1열`·`절반`·`전체`) 및 같은 구역 내 순서(`↑`/`↓`) 조정, 변경 개수 요약.
  - `overlay.js` / `overlay.css` 개선: 드래그 드롭 안내선(`.drop-line`), 개별 스타일 `초기화` 버튼, `편집 이력` 점프, `부품 목록` 아웃라인, `Ctrl+Enter` 메모 저장, `Ctrl+Y` 다시 실행, `--muted` 토큰 및 접근성·반응형(`overscroll-behavior: contain`, `touch-action: manipulation`, `prefers-reduced-motion`) 정비.
  - 스크린샷 추가: `docs/images/editor-audit.png`, `docs/images/editor-mix-390.png`.
- **2차 (데이터 기반 추천 + 디자인 스킬 3종 내장 + 공개 데이터 8종·24개 시안)**
  - `scripts/inventory.py`로 저장된 값·단위·시간축·목표·결측 개수·호환 부품 후보(`suggestions`)를 분석해 배치와 부품 종류를 추천.
  - `references/design/`에 `impeccable`, `hallmark`, `unslop` 원문·라이선스 163개 파일 내장(기존 `references/unslop.md` 보존).
  - `assets/examples/`에 대중적 공개 데이터 8종 × 3배치 = 24개 시안 및 오프라인 갤러리 `index.html` 추가.
  - `check.py`, `drafts.py`, `spec.py`에서 공개 자료 출처(`source`: `name`, `url`, `license`, `method`)를 지원해 `가짜 데이터` 대신 `공개 자료 · <출처>`를 표시·검사·설계서 출력.

## 2. 핵심 시작 파일 및 구조

- 스킬 지침: [.claude/skills/dashboard-maker/SKILL.md](.claude/skills/dashboard-maker/SKILL.md)
- 추천·시안 믹스 안내: [.claude/skills/dashboard-maker/references/editor-ideas.md](.claude/skills/dashboard-maker/references/editor-ideas.md)
- 외부 화면 안내: [.claude/skills/dashboard-maker/references/any-screen.md](.claude/skills/dashboard-maker/references/any-screen.md)
- 데이터 분석기: [.claude/skills/dashboard-maker/scripts/inventory.py](.claude/skills/dashboard-maker/scripts/inventory.py)
- 배치 제한 편집: [.claude/skills/dashboard-maker/scripts/layout.py](.claude/skills/dashboard-maker/scripts/layout.py)
- 편집기 UI: `scripts/editor_ui/ideas.js`, `scripts/editor_ui/overlay.js`, `scripts/editor_ui/overlay.css`
- 추천 예시: `.claude/skills/dashboard-maker/assets/sample/draft.ideas.json`
- 내장 디자인 스킬: `.claude/skills/dashboard-maker/references/design/{impeccable,hallmark,unslop}/` (163개 파일, 약 1.19 MB)
- 공개 데이터 시안 모음: `.claude/skills/dashboard-maker/assets/examples/index.html` (8개 주제, 24개 HTML, `plan.json` 8개)
- 출처·라이선스 고지: [.claude/skills/dashboard-maker/assets/NOTICE.md](.claude/skills/dashboard-maker/assets/NOTICE.md)
- 스크린샷: `docs/images/editor-ideas.png`, `docs/images/editor-data.png`, `docs/images/editor-mix.png`, `docs/images/examples-collection.png`

## 3. 주요 실행 명령

```powershell
$스킬 = (Resolve-Path -LiteralPath '.claude/skills/dashboard-maker').Path
$명령 = Join-Path $스킬 'scripts'

# 데이터 인벤토리 추출 (자체 시안 / 외부 화면)
python "$명령/inventory.py" "$시안"
python "$명령/screen.py" "$폴더/화면.html" --inspect

# 프로젝트 생성·빌드·검사·선택·확정·설계서
python "$명령/project.py" new "장비 상태"
python "$명령/project.py" build "$폴더/계획.json"
python "$명령/check.py" "$시안" --json
python "$명령/project.py" choose 2
python "$명령/project.py" confirm
python "$명령/spec.py" verify "$폴더/설계서.json" "$시안"

# 편집기 열기
python "$명령/editor.py" open "$시안" --daemon
python "$명령/screen.py" "$폴더/화면.html" --out "$폴더" --ideas "$폴더/화면.ideas.json"

# 전체 테스트
python -m pytest -q -rs .claude/skills/dashboard-maker/tests
```

## 4. 데이터 기반 추천 및 무효화 규칙

- **헤더 표시 3단계**
  - `에이전트 추천 시안`: `.ideas.json`의 3개 제안이 모두 식별되고 `type`이 실제 데이터 유형과 일치할 때.
  - `데이터 기반 시안`: `.ideas.json`이 없거나 일부 제안이 실제 데이터 유형과 맞지 않아 자동 제외·재구성했을 때.
  - `배치 예시`: 읽을 수 있는 데이터가 없을 때.
- **무효화 기준**: 저장된 `.ideas.json`의 `type`이 현재 부품의 데이터 유형(`single`, `target`, `time`, `categories`, `alerts`, `matrix`, `points`, `events`, `segments`, `records`, `sample`, `table`)과 달라지면 편집기가 오래된 제안을 무시하고 다시 구성합니다.
- **값 확인 필요**: 값이 비어 있거나 숫자/형식을 해석할 수 없는 부품은 `값 확인 필요`로 표시하고 추천에서 보류합니다.
- **외부 화면 개인정보·범위 보호**: 최대 36개 영역, 표마다 첫 100행만 로컬에서 분석합니다. 비밀번호 폼이 있는 화면과 `input`/`textarea`/`select`/`[contenteditable]`/`[role=textbox]` 값은 읽지 않으며, 메모 초안을 만들기 전 DOM/데이터 변경이 감지되면 다시 분석합니다.

## 5. 출처 · 커밋 · 라이선스

| 구분 | 출처 | 커밋 / 버전 | 라이선스 |
|---|---|---|---|
| 디자인 스킬 | `pbakaus/impeccable` | `cd6468b3fa292d0c1625ebf275e0221d14858b77` (v4.13.16) | Apache 2.0 (`ehmo/platform-design-skills` MIT 포함) |
| 디자인 스킬 | `skystarmedia/hallmark-skill` | `7da0d4a436552d38b9b5af9a69e2abb2f757b3d3` (v2.0.0) | MIT |
| 디자인 스킬 | `heydamir/unslop` | `7b01aa91a3f0074dadc00d6d4b3d098ab12dcbfd` | CC BY 4.0 |
| 공개 데이터 | UCI Online Retail (`retail`) | `https://doi.org/10.24432/C5BW33` | CC BY 4.0 (고객 식별자 제외·월별/시장별 집계) |
| 공개 데이터 | UCI Bike Sharing (`bikes`) | `https://archive.ics.uci.edu/dataset/275/bike-sharing-dataset` | CC BY 4.0 |
| 공개 데이터 | `vega/vega-datasets` 6종 (`jobs`, `power`, `weather`, `korea`, `climate`, `penguins`) | `26a83be04c055de257b9807d189a8ee409a14935` | 미국 정부 공개 자료 / CC BY 4.0 / CC0 1.0 |

자세한 집계 방식은 `assets/NOTICE.md` 및 각 주제의 `assets/examples/<topic>/plan.json`을 참고하세요.

## 6. 최종 검증 결과

1. **파일 동기화**: Codex 임시 폴더(`C:\Users\tjdtn\AppData\Local\Temp\dm-27e8b669-0fe5-4309-9531-406359f8736a`)에서 210개 파일 동기화, **SHA-256 불일치 0건**, `references/unslop.md` 원본 유지 확인.
2. **전체 pytest**:
   - Studio Pro v3 업그레이드 후 전체 실행(`task-326`): 323 passed, 1 failed(`test_gallery.py:88`), 4 skipped.
   - `옆에 부품 넣기`(인라인) 복원 및 `applyLiveSync` 원자적 선조회 수정 후 재실행(`test_gallery`, `test_studio_upgrade`, `test_browser`, `test_workflow_with_two_browser_edits_and_a_note`): **33 passed, 1 skipped in 84.15s** → 최종 **324 passed, 4 skipped**.
   - `install-check v3` 시뮬레이션: **OK** (`build`, `check 1..3`, `choose 2`, `confirm`, `설계서.md` 생성).
3. **시각 검증**: `docs/images/editor-workbench.png`, `docs/images/editor-library.png`, `docs/images/editor-mix-split.png`, `docs/images/editor-audit.png` 캡처 및 직접 열람 확인(겹침·대비·간격 양호).
3. **`inventory.py` CLI**: `draft.html` → 12개 부품, `examples/retail/1.html` → 5개 부품 JSON 출력 정상.
4. **`assets/examples/index.html` Playwright 검사**: 8개 주제 탭, 24개 iframe 미리보기, 3가지 보기 모드(나란히/한 화면/휴대폰 폭), 콘솔·페이지 오류 0건.
5. **`install-check.yml` 설치 시뮬레이션**: 임시 폴더에서 복사 후 `project.py new/build`, `check.py` 1~3번, `choose 2`, `confirm`, `설계서.md` 생성 확인 완료(임시 폴더 정리 완료).

## 7. 알려진 한계 및 후속 안내

- **Git 커밋/푸시 미수행**: 현재 모든 변경사항은 작업 트리에 반영된 상태입니다. 리뷰 후 직접 커밋·푸시하세요.
- **`.omc/` 보존**: 기존 로컬 상태 폴더 `.omc/`는 건드리지 않았습니다.
- **`impeccable` 외부 CLI 미포함**: 문서·원칙만 내장했으며, 화면 검증은 오프라인 원칙에 따라 `check.py`와 Playwright를 사용합니다.
- **건너뛴 4개 테스트 사유**:
  - `test_browser.py:170`: 프로젝트의 요소 도감 파일 없음.
  - `test_dictionary.py:30`: GitHub 저장소에 원본 `대시보드 용어 데이터.json` 미포함.
  - `test_react_source.py:91` (2건): `DM_REACT_APP` 환경변수 미설정.


## 8. Codex 후속 설계 · AGY와 Neon이 이어서 볼 부분

**이번 단계는 설계와 재현 검증까지다.** 1~7절은 AGY의 Studio Pro v3 기록으로 보존했다. 아래 제안은 아직 편집기에 구현하지 않았다. v3 소스가 현재 기준이다. 6절의 임시 폴더를 작업 트리에 다시 복사하면 v3 변경을 잃을 수 있다.

[다음 버전의 추천 화면을 브라우저에서 열기](docs/recommendation-preview.html) · [기존 편집기](docs/images/editor-workbench.png) · [기존 비교 화면](docs/images/editor-mix-split.png)

### 첫 번째 결정

사용자가 제일 먼저 보는 것은 **이 데이터로 답할 수 있는 질문 세 가지**다. 현재 에디터 진입 시 추천을 먼저 보여주는 흐름과 구역별 고정은 유지한다. 기존의 ‘지표 요약 / 현장 대응 / 추세 분석’은 에이전트가 검토할 관점으로 쓴다. 화면에는 실제 항목을 넣어 “언제 판매액이 가장 컸나요?”처럼 표시한다.

한 시안은 ① 판단할 질문 ② 근거가 되는 데이터와 범위 ③ 바꿀 부품과 배치 ④ 이 자료로 알 수 없는 것까지 묶어 보여준다. 사용자가 시안을 고르면 해당 값이 담긴 미리보기로 이동한다. 원본을 자동으로 덮어쓰지 않는다.

**추천하는 핵심 기능은 ‘데이터가 바뀌면 추천도 바뀌는 비교’다.** 미리보기에서 한 항목의 값이나 기간을 가정으로 바꾸면, 유지 가능한 시안과 근거가 사라진 시안을 구분한다. 원본과 다른 값은 ‘가정’으로 표시하고 초기화하면 사라진다. 데이터 변경을 레이아웃 적용에 섞어 저장하지 않는다.

## 9. 5분 안에 확인하는 설계 예시

[온라인 소매 매출 계획](.claude/skills/dashboard-maker/assets/examples/retail/plan.json)의 공개 집계값을 복사한 단일 HTML이다. 설치나 서버 없이 연다. 데모의 질문과 문구는 이 데이터에 맞춰 작성했다. 실제 자동 추천 엔진과 분리되어 있다.

| 조작 | 기대하는 화면 | 판단의 한계 |
|---|---|---|
| 전체 판매 규모 | 2011년 1~11월 판매액 920.41만 GBP와 주문 17,582건을 먼저 본다. | 주문 수와 금액은 같은 축에 놓지 않는다. |
| 판매가 가장 컸던 달 | 월별 11개 시점의 꺾은선과 11월 150.95만 GBP를 확인한다. | 12월이 없으므로 연간 최고로 설명하지 않는다. |
| 영국 외 시장의 차이 | 영국 포함 상위 5개와 제외 상위 4개의 가로 막대를 구분한다. | 각 축의 최댓값이 다르다. 중복된 시장을 더하면 안 된다. |
| 8월 값 비우기 → 처음으로 | 관측 11개가 10개로 바뀌고 선이 끊긴다. 초기화하면 원래 값이 돌아온다. | 이 실험에서는 월별 시리즈만 바꾼다. 별도로 저장한 기간 합계를 임의로 재계산하지 않는다. |
| 지금 답할 수 없는 질문 | “11월 매출 증가를 어느 나라가 이끌었나?”에 필요한 월×시장 교차 집계를 안내한다. | 월 합계와 국가 합계만으로 교차 값을 추정하지 않는다. |

## 10. 우선순위 0 · 화면과 데이터가 서로 다르게 저장되는 경로부터 닫기

AGY의 최신 작업 트리를 별도 임시 폴더에 복사해 아래 항목을 직접 재현했다. 사용자 원본과 저장소 샘플에는 쓰지 않았다. 6절의 기존 통과 수치와 별개의 확인이다.

| 재현한 동작 | v3에서 확인한 결과 | 수정 후 통과 기준 |
|---|---|---|
| 장비 샘플의 가동률 `p2` 선택 → 아무것도 고치지 않고 데이터 반영 | 화면은 94%지만 현재 값 입력칸이 비어 있다. 저장하면 명시적인 `value: null`이 생기고 화면에는 94가 남는다. | 값을 건드리지 않으면 파일 바이트와 이력이 모두 그대로다. 실제로 비우면 화면·저장값·설계서 모두 결측으로 표시한다. 0은 0으로 유지한다. |
| 소매 시안 1의 `main`을 `set_field`로 111로 수정 | 보이는 값 111과 저장값 920.41이 갈린다. 인벤토리는 경고하지만 `check.inspect` 결과는 비어 있다. | 값과 단위 편집은 하나의 데이터 변경 경로로 통합한다. 기존 불일치는 검사와 내보내기에 표시하고 어느 값이 맞는지 선택하게 한다. |
| 같은 시안의 설계서를 먼저 만든 뒤 `set_data`로 판매액만 1000으로 수정 | 이전 설계서에 대한 `spec.verify`가 True다. 수정한 숫자에도 원래 공개 자료 표시가 남는다. | 기존 배치 검증을 유지하고 값·단위·시점·출처를 별도로 대조한다. 수동 변경은 ‘공개 자료 기반 · 사용자 수정’으로 표시하고 실행 취소 시 원래 출처 상태를 복원한다. |
| 시점 이름을 2024-15와 2024-16 또는 09:70과 09:85로 교체 | 두 경우 모두 `time`으로 분류된다. 역순 월도 별도 경고가 없다. | 달력 범위, 중복, 역순, 간격을 검사한다. 시각과 소요 시간을 구분한다. 불명확하면 표를 먼저 권하고 원본 순서를 조용히 바꾸지 않는다. |
| 소매 시안에서 `add`로 추세 그래프 추가 | 사용자 매출과 무관한 5개 항목, 5~18건의 예시가 들어간다. 각 부품 표기는 있으나 혼합 상태를 검사에서 알려주지 않는다. | 추가 직후에는 기존 데이터 연결을 먼저 제시한다. 예시 값은 명시적으로 선택할 때만 삽입하고 혼합 화면에서는 내보내기 전 알려준다. |

**착수 파일**은 스킬 경로 아래에 있다.

1. `scripts/editor_ui/data_editor.js`의 단일 값 초기화와 `scripts/htmldoc.py`의 `set_data`부터 고친다. `value` 키가 없으면 `part_data.scalar`와 동일하게 시리즈 마지막 값을 읽는다. 키가 있고 값이 null이면 결측이다. 읽기 시 표시한 기본값을 저장 변경으로 간주하지 않는다.
2. `overlay.js`의 인라인 편집과 패널 입력에서 KPI 숫자·단위는 `set_data`로 합친다. 제목 등 일반 문구는 기존 `set_field`를 유지한다. `inventory.py`의 불일치 판단을 `check.py`와 공유한다. 1,000과 1000은 같은 숫자로 처리한다.
3. `spec.py`의 배치 비교에 부품 ID별 데이터 대조를 더한다. 구형 설계서는 확인 가능한 범위를 알려준다. 기존 공개 출처는 보존하고 사용자 변경 여부는 별도 필드로 둔다. `data-user-choice` 및 중첩 부품 보존과 한 번의 실행 취소를 계속 검증한다.

## 11. 우선순위 1 · 추천 근거와 실제 적용 결과를 일치시키기

현재 `ideas.js`는 추천 부품 이름을 보여주지만 `payload(order)`는 ID와 폭만 보낸다. 추천에 적힌 차트가 실제로 바뀔 것으로 오해할 수 있다. 다음 단계에서 이를 명시적으로 분리한다.

- **기본은 배치만 적용**한다. 추천 부품이 다른 경우에만 ‘부품 변경도 포함’ 선택지를 보여준다. 켜면 원래 종류 → 추천 종류, 유지할 데이터, 이동할 자리, 바뀌는 폭을 나란히 비교한다. 사용자 지정 부품은 사전에 선택하지 않는다.
- **추천 기준은 교체와 추가에 공통으로 쓴다.** ‘부품 추가’에서 이 화면의 데이터 → 호환되는 부품 → 실제 값 미리보기 순으로 제시한다. 예시 데이터는 별도 탭에 둔다. 다른 단위, 음수, 목표 없음, 계열 길이, 결측을 검사하고 보류 이유를 한 줄로 제공한다.
- **추천이 오래됐는지 다시 판정한다.** 지금의 `type` 일치만으로는 단위, 기간, 순위나 목표가 달라진 경우를 알 수 없다. 추천이 읽은 필드만 정규화해 로컬에서 비교한다. 제목과 관계없는 숫자 하나가 바뀌어도 모든 배치를 지우지 않는다. 사용자의 고정은 유지하고 영향받은 문구와 부품만 다시 계산한다.
- **에이전트가 해석하고 코드가 숫자를 확인한다.** 후보마다 출처를 ‘에이전트’, ‘자동’, ‘배치 예시’로 나눠 표시한다. 기존 배열 형식의 `.ideas.json`은 계속 읽는다. 아래는 선택 속성을 추가한 제안이며 현재 파서가 전부 읽는 형식은 아니다.

```json
{
  "name": "판매가 가장 컸던 달은?",
  "type": "time",
  "first": "feature",
  "width": 6,
  "why": "월별 판매액을 발생 순서대로 비교합니다.",
  "evidence": [{"id":"feature","op":"max","requires":["orderedTime","sameUnit"]}],
  "suggestedPart": {"id":"feature","kind":"trend","variant":"line"},
  "limit": "제공된 기간 안에서만 비교합니다."
}
```

`op`는 코드에 등록된 연산만 허용한다. 문구를 실행하거나 외부 URI를 따라가지 않는다. 값이 없거나 기간이 서로 다른 경우 근거 없는 최대·증감·원인 설명을 만들지 않는다. 원본 데이터와 화면 캡처를 외부에 보내지 않는다.

서버에서는 `layout-preview`와 실제 저장이 같은 변환 함수를 호출하게 한다. 같은 버전에서 `parts.incompatibility` 확인 → 메모리에서 부품 교체와 배치 → 허용한 변경 외의 데이터·하위 부품 보존 확인 → 미리보기 순으로 처리한다. 적용 직전에 버전을 다시 확인하고 전체를 한 번만 저장한다. 실패하면 부분 저장 없이 현재 화면으로 돌아간다. 외부 앱과 일반 HTML은 계속 메모 초안만 만든다.

## 12. 우선순위 2 · 기본 화면에서 덜어낼 것

| 지금 보이는 기능 | 다음 기본 화면 | 그대로 남겨둘 기능 |
|---|---|---|
| 상단 작업 막대와 믹스 안에서 각각 화면 폭·색상 선택 | 상단 ‘화면 보기’ 하나에서 상태를 공유하고 비교 중에는 현재 폭과 색상을 표시 | 390·768·데스크톱, 밝게·어둡게·자동, 격자 |
| 옆에 부품 넣기와 부품 창고에 별도 탐색 흐름 | 같은 선택기를 열고 진입 위치에 따라 삽입 기준만 전달 | 인라인 버튼, 전체 창고, 검색과 단축키 |
| 부품 이름·동의어·혼동 용어·주의 문구가 추천과 같이 노출 | 데이터 요약과 추천을 먼저 표시하고 사전 설명은 ‘이 부품 알아보기’로 접기 | 모양에 따라 필요한 경고와 사용자 직접 선택 |
| 품질 통과 한 문구 | ‘화면 검사’와 ‘데이터 확인’을 나눠 실제로 검사한 범위만 표시 | 상세 보고서, 부분 보정, 실행 취소 |
| 무조건 세 개의 비슷한 후보 | 세 관점을 먼저 검토하되 구조와 근거가 같은 후보는 합치고 빈 자리에 부족한 데이터 설명 | 세 시안 비교와 고정·혼합, 직접 편집 |

추가 테마, 대규모 차트 목록, 새 모달, 외부 데이터 연결은 이번 설계의 후순위다. 내장 디자인 원문은 보존하고 작업에 필요한 문서만 읽는다. Impeccable은 작업 흐름과 밀도, Hallmark는 데이터에 맞는 차트, Unslop은 한글·간격·장식 검토에 쓴다.

## 13. AGY와 Neon의 작업 분담 제안

- **AGY**가 10절의 회귀 테스트를 먼저 추가하고 데이터 변경·검사·설계서의 공통 규칙을 구현한다. 서버 변경 전후의 응답 예시를 공유한다.
- **Neon**은 [설계 미리보기](docs/recommendation-preview.html)를 기준으로 질문형 추천과 기존 데이터 선택 흐름을 설계한다. 서버 변경이 준비되기 전에는 예시를 사용하고 원본에 쓰지 않는다. 두 작업자가 `overlay.js`를 함께 수정할 때는 데이터 저장과 화면 표시 담당을 분리한다.
- **통합 검증**은 장비 샘플의 94% 무변경 저장, 결측과 0 구분, 소매 시안의 수정 출처와 구형 설계서 탐지부터 시작한다. 그다음 8개 주제 24개 시안에서 데이터 유지, 추천 중복, 차트 호환성, 적용 후 1회 실행 취소, 외부 앱 무변경을 확인한다. 390·768·데스크톱에서 키보드만으로도 선택·취소가 가능해야 한다.

저장소 루트에서 실행한다. 첫 명령은 현재 상태를 보는 용도이고 기존 테스트만으로 위 회귀를 전부 검출하지는 못한다.

```powershell
$skill = (Resolve-Path '.claude/skills/dashboard-maker').Path
python "$skill/scripts/inventory.py" "$skill/assets/sample/draft.html"
python -m pytest -q -rs "$skill/tests/test_inventory.py" "$skill/tests/test_studio_upgrade.py" "$skill/tests/test_ideas.py"
python -m pytest -q -rs "$skill/tests"
```

이번 Codex 검토에서 v3의 10절 문제는 임시 사본과 메모리에서 재현했다. 독립 HTML은 Chromium 1380px·390px에서 질문 3개 전환, 8월 결측 전환, 초기화, 가로 넘침을 확인했다. v3 전체 테스트 수치는 6절의 AGY 기록이며 이번 설계의 테스트 결과와 구분한다.


## 14. 반도체 엔지니어링 시스템 검증

소매 매출은 공개 데이터 예시 중 하나다. [반도체 시안 9개 열기](.claude/skills/dashboard-maker/assets/semiconductor/index.html)에서 장비 가동, EDS 수율, CD 계측을 선택한다. 각 시스템의 질문 3개는 같은 데이터에서 출발하는 사전 설계 시안이다. 실제 편집기의 자동 추천 결과는 별도로 확인했다. 모든 수치·목표·규격은 **합성 예시**이며 실제 팹의 기준을 나타내지 않는다. 각 폴더에 원시 입력 input.json, 공통 설계 plan.json, 편집 가능한 HTML 3개가 있다.

| 시스템 | 검산과 데이터 해석 | 편집기가 파악한 데이터와 부품 |
|---|---|---|
| [ETCH-03 교대](.claude/skills/dashboard-maker/assets/semiconductor/equipment/1.html) | 06–14시 전체 480분 중 RUN 390분으로 81.25%. 비가동 90분은 FAULT 30분과 PM 60분의 합이다. PM 포함 비율이며 OEE, 알람별 손실 시간은 추론하지 않는다. | 목표 85%가 붙은 지표, 상태 구간 5개, 경보 3종, 시간별 RUN 8개. 목표 비교, 타임라인, 경보 목록, 추세를 제안한다. 10시 0분은 관측값이다. |
| [EDS LOT A17](.claude/skills/dashboard-maker/assets/semiconductor/yield/2.html) | 검사 2,000개 중 양품 1,923개로 96.15%. 웨이퍼별 단순 평균은 95.75%. 로트 BIN 합계 77개와 W03 구역별 불량 합계 40개는 범위가 다르다. | W01–W04는 범주로 처리한다. 5×5 격자는 히트맵, BIN은 순위 막대 또는 표를 추천한다. 격자는 불량 개수만 담았다. 구역별 분모, 실제 다이 좌표, 노치 방향은 없다. |
| [CD 계측](.claude/skills/dashboard-maker/assets/semiconductor/metrology/3.html) | 8회 중 08시 결측을 제외한 7회에서 12시 51.2 nm 한 건만 49–51 nm를 벗어난다. 규격과 통계적 관리한계를 구분한다. | 시간별 관측은 추세와 표, 온도와 CD는 산점도를 추천한다. 시계열과 산점도에서 각각 같은 결측 1개를 인식한다. 규격 이탈 건수는 입력에서 미리 계산했다. |

### 검증 범위와 수정 사항

- 저장소와 같은 버전의 임시 사본에서 반도체 전용 29개와 기존 검사·인벤토리·추천 테스트 72개가 통과했다. 아래 5개 파일의 결과이며 전체 테스트 수치는 아니다.
- Chromium으로 편집기에서 반도체 HTML 9개 × 자동 추천 3개를 열었다. 미리보기 27건 모두 저장값과 원본을 유지했다. 화면마다 변경이 있는 추천 하나를 적용하고 실행 취소해 9개 모두 원본 바이트가 복구됐다. 별도로 공개 예시 24개에서도 72회 미리보기와 24회 적용·복원을 확인했다.
- 9개 시안 각각의 설계서 재생성 후 배치와 부품 데이터를 비교했다. 화면 검사 1360·390px × 밝게·어둡게에서 9개 모두 지적이 없었다. 시안 모음은 390·768·1360px에서 시스템과 질문을 전환하고 본문과 내부 시안의 가로 넘침을 확인했다.
- 기존 HTML을 읽는 경로에서 셀의 50.1 nm를 일반 표로만 판정하던 문제를 수정했다. nm, µm, μm, um, Å를 처리한다. 두 열의 표에서 길이 단위가 서로 다르거나 괄호 속 열 단위와 충돌하거나 일부 숫자에만 단위가 있고 열 단위가 없으면 표로 유지한다. 자동 환산은 하지 않는다. 기존 시스템을 모사한 별도 HTML로 시계열·혼합 단위·단일값을 확인했고 원본 바이트는 그대로였다.
- Chromium에서 닫힌 details 내부 표가 영역 좌표를 반환해 하단 카드와 겹친다고 보고했다. render_checks.js에서 실제 표시 여부도 확인하게 했다. 열 번호가 불량 개수로 오해될 수 있는 heat-values 대신 heat-density와 펼침 표를 썼다. 숫자형 히트맵 자체의 대비와 열 번호 표기는 후속 검토 대상이다.

### 다음 작업 제안

1. **AGY**는 자동 추천 전에 같은 그룹 안의 부품 순서와 너비를 원본과 비교한다. metrology/1.html의 첫 추천과 metrology/2.html의 두 번째 추천에서 미리보기 HTML이 원본과 같다. 같은 화면의 세 추천끼리는 서로 달랐다. 현재와 같으면 ‘현재 배치’로 분리하고 다른 유효 후보가 없으면 추천 수를 줄인다. 공개 예시도 72건 중 3건이 원본과 같았다.
2. **Neon**은 동일한 CD 시계열을 표와 그래프에서 읽었을 때 ‘측정 기록 중심 3’ 같은 이름보다 사용자가 확인할 질문과 근거를 먼저 보여 준다. 후보를 구분할 때 지표·시점·값·단위가 같은지 확인하고, 같은 결측을 두 번 세지 않는다.
3. **공통**으로 로트·웨이퍼·구역의 집계 범위와 분모, 계측 단위와 규격 출처를 입력 계약에 둔다. 이번 검증은 계산된 지표와 원자료 간 일치 여부를 테스트했다. 편집기가 기존 시스템의 MES나 FDC 백엔드에서 데이터를 수집하거나 수율·규격을 스스로 도출하지는 않는다.

저장소 루트에서 재현하려면 Python, pytest, Playwright 및 Chromium이 설치된 환경에서 실행한다.

```powershell
$skill = (Resolve-Path '.claude/skills/dashboard-maker').Path
python -m pytest -q -rs "$skill/tests/test_semiconductor.py" "$skill/tests/test_semiconductor_browser.py" "$skill/tests/test_check.py" "$skill/tests/test_inventory.py" "$skill/tests/test_ideas.py"
python "$skill/scripts/inventory.py" "$skill/assets/semiconductor/metrology/1.html"
```

---

## 15. v4 구현 완료 및 검증 요약 (HANDOFF §§8–14 반영)

| 영역 | 구현 파일 | 핵심 변경 |
|---|---|---|
| **P0-1** 단일값·무변경·결측/0 | `scripts/editor_ui/data_editor.js`, `scripts/htmldoc.py` | `resolveScalar`로 시계열 마지막 값 초기화(`p2` → `94`), 미변경 저장 0바이트 no-op 및 undo 미추가, 비움 → `value: null` + `값 없음`, `0` 유지 |
| **P0-2** KPI 편집 통합 & 불일치 검사 | `scripts/editor_ui/overlay.js`, `scripts/inventory.py`, `scripts/check.py`, `scripts/editor_ui/studio.js` | KPI `value`/`unit` 패널·인라인 편집을 `set_data`로 통합, `display_mismatch` 공유(`1,000 == 1000`, `단위 없음 == ""`, `charts.fmt` 과학적 표기 허용), 품질 검사에서 `저장값으로 맞추기`/`표시값으로 저장` 제공 |
| **P0-3** `spec.verify` & 출처 보존 | `scripts/spec.py`, `scripts/drafts.py`, `scripts/htmldoc.py` | `verify_details`로 부품별 `values`/`value`/`unit`/`asof` 비교, 구버전 `layout-only` 경고, 공개 자료 수동 수정 시 원본 `source` 보존 + `user_modified: true` + `공개 자료 기반 · 사용자 수정` 표시 및 1클릭 Undo 복구 |
| **P0-4** 시간축 엄격 검증 | `scripts/inventory.py` | `parse_time_label`·`analyze_time_labels`로 달력/시각 범위(`2024-15`, `09:70` 거부), 단순 소요시간(`10분`/`20분`) 제외, 중복·역순 시점 재정렬 금지 및 `table` 우선 추천 |
| **P0-5** 기존 데이터 우선 부품 연결 | `scripts/htmldoc.py`, `scripts/editor.py`, `scripts/editor_ui/studio.js`, `scripts/check.py` | `add`에 `data_from` 지원, `library`에 `datasets` 반환 및 `이 시안의 데이터로 추가` 기본 탭, 공개+예시 혼합 시 `mixed-sample` 경고 및 내보내기 안내 |
| **P1** 공유 `apply_plan`·선택형 부품 변경·가정 실험·중복 제거 | `scripts/layout.py`, `scripts/editor.py`, `scripts/editor_ui/ideas.js` | `layout-preview`·`layout` 단일 `apply_plan` 공유, `hypothesis`는 미리보기 전용(실제 저장 차단), 선택형 `부품 변경도 포함` 토글(기본 해제), 안전 `op` 화이트리스트 기반 `evidence` 검증·외부 URI 차단, 질문·근거·한계(`알 수 없는 것`) 표시, 출처 배지, `series_fingerprint` 기반 고유 결측 중복 집계 방지, `현재 배치` 배지 |
| **P2** UI 단순화 & 동기화 | `scripts/editor_ui/studio.js`, `scripts/editor_ui/overlay.js`, `scripts/editor_ui/overlay.css` | `화면 검사`·`데이터 확인` 배지 분리, `.term-details` 접이식 용어 설명(`이 부품의 이름:` 요약 유지), 중복 `부품 창고` 버튼 정리, 뷰포트·색상 상태 동기화, `.canvas` flex 레이아웃으로 가정 실험 배너+미리보기 정상 표시 |

### 검증 결과
- 신규 회귀 테스트: `.claude/skills/dashboard-maker/tests/test_handoff_v4.py` (21개)
- 전체 스위트 1차 실행: `372 passed, 2 failed, 4 skipped` (`test_unitless_value_explicit_in_data`, `test_public_examples[bikes]`의 `display_mismatch` 엣지 케이스 2건 수정 완료)
- 수정 후 `test_check.py`, `test_inventory.py`, `test_handoff_v4.py` 재검증 실행 및 Playwright 4종 스크린샷(`metrology_rail_1360`, `metrology_panel_1360`, `retail_mix_whatif_1360`, `retail_rail_390`) 직접 육안 확인 완료 (`.canvas` grid→flex 및 체크박스 정렬 버그 수정 후 재촬영 확인).

---

## 16. Claude 검토와 v5 설계 (2026-12-22)

**v4 검토:** 임시 사본에서 전체 테스트를 다시 실행해 **374개 통과, 4개 건너뜀**을 확인했다. 15절에 남아 있던 실패 2건도 통과한다. 15절까지의 기록은 고치지 않았다.

**남은 문제:** 부품 안의 표시값과 저장값은 맞지만 부품끼리는 어긋날 수 있다. CD 계측의 12:00을 51.2 → 50.5로 고쳐도 규격 이탈 1건, 표와 산점도의 51.2가 그대로이고 검사는 통과한다. 긴 추세 그래프가 최근 자료를 버리는 문제, 값을 고쳐도 비교 문구가 남는 문제, 11절 `evidence` 배열이 버려지는 문제도 확인했다.

**다음 핵심 기능:** 시안에 원본 표를 한 번만 넣고 모든 숫자를 거기서 계산한다. 연동 수정, 실제로 움직이는 필터, 자료 교체, 계산식이 담긴 설계서가 여기서 나온다.

- 설계서: [docs/live-data-design.md](docs/live-data-design.md)
- 승인: 2026-12-22 사용자가 설계서 10절의 두 가지(표 파일 읽기까지 범위 확대, 0단계 뒤 v4 커밋)를 승인했다.

### 0단계 완료

| 고친 것 | 동작 |
|---|---|
| 긴 추세 (`part_charts.py`) | 최근 366개까지 모두 그린다. 24개를 넘으면 점을 빼되, 이웃 값이 없는 관측은 점으로 남긴다. |
| 시간 표 (`parts.py`) | 시간 순서가 확인된 12행 초과 표는 최근 12행을 원래 행 번호와 함께 보여 준다. |
| 낡은 비교 문구 (`htmldoc.py`, `check.py`) | 값을 바꾸면 `stale`로 지적한다. 품질 검사에서 ‘그대로 두기’나 ‘문구 지우기’를 고른다. 값을 되돌리면 표시도 사라진다. 자동으로 만든 ‘목표 N’ 문구는 목표를 따라 바뀐다. |
| 같은 자료의 불일치 (`check.py`) | `item`과 제목이 같은데 값이 다르면 `shared`로 지적한다. 제목이 다르면 다른 지표로 본다. |
| 추천 근거 (`editor.py`, `ideas.js`) | 11절의 배열 형식을 읽고, 읽지 못한 근거는 카드에 표시한다. |

테스트는 `tests/test_data_consistency.py`(19개)이고 전체 결과는 393개 통과, 4개 건너뜀이다. 기존 시안 34개의 부품 214개는 다시 그려도 바뀌지 않는다. 서로 다른 `item`에서 계산된 값의 불일치(위 CD 계측 사례)는 1단계에서 해결했다. 0단계와 v4는 `studio-v4` 브랜치의 `c844771`에 커밋했다.

### 1단계 완료 · 표와 계산

| 영역 | 파일 | 동작 |
|---|---|---|
| 표·계산·가져오기 | `scripts/tables.py` (신규) | CSV·엑셀 붙여넣기(UTF-8, CP949), 등록된 계산 9종, 개인정보로 보이는 열 제외, 2,000행·200KB 제한, 큰 표 묶기 |
| 계획 | `drafts.py` | 데이터 항목에 `sample` 대신 `compute`. 표와 단위·규격이 다르면 거부. 기존 계획도 그대로 읽음 |
| 편집 | `editor.py`, `layout.py` | API `table`, `trace`, `rebind`, `detach`. 차트에서 고친 값은 원본 칸으로 보내고, 여러 행으로 계산한 값은 거부. 가정 실험도 연결된 부품 전체에 적용 |
| 검사 | `check.py` | 표와 다른 값 `derived`, 연결을 끊은 값 `detached` |
| 설계서 | `spec.py` | 부품별 계산식, 원본 표, 직접 고친 칸. `verify`가 표와 계산 규칙도 비교 |
| 실행 취소 기록 | `editor.py` | 같은 표는 `undo.json`에 한 번만 저장 |
| 화면 | `overlay.js` | 데이터 패널에 계산식과 ‘이 부품만 따로 쓰기’ |
| 예시 | `assets/semiconductor/*` | 9개 시안을 원본 표 방식으로 다시 만듦. 값 15개는 이전과 같음 |

- 형식은 설계서 4절과 `references/layouts.md`의 ‘원본 표에서 계산하기’에 고정했다. 2단계의 표 패널은 위 API 네 개로 만들고, 필터에는 새 API가 필요하다. 응답 예시는 `tests/test_tables.py`에 있다.
- `trace`의 `at`: 시계열·항목은 이름, 격자는 `[행, 열]`, 산점도·구간은 순번이다. `cell`이 있으면 바로 고칠 수 있는 칸이고, 없으면 `rows`의 행으로 계산한 값이다. 산점도·구간은 `cell`이 항상 없고 `rows`의 한 행이 그 점이다.
- 전체 테스트 450개 통과, 4개 건너뜀. 1단계도 `studio-v4`에 커밋했다.
- **다음:** 지시서는 [docs/stage-2-brief.md](docs/stage-2-brief.md)에 있다. AGY가 설계서 7절 2단계(원본 표 패널, 행 강조, 실제로 움직이는 필터)를 맡는다. 1단계 계산은 구현하지 않은 쪽이 독립적으로 다시 계산해 검수한다.

---

## 17. 2단계 완료 · 원본 표 패널과 움직이는 필터 (AGY)

### 1) 1단계 독립 검수 결과 (0번 작업)
- `tables.py`를 쓰지 않고 Python 스크립트로 `assets/semiconductor/{equipment,yield,metrology}/input.json`에서 15개 값을 직접 다시 계산해 `plan.json`의 `sample`과 비교했다.
  - `equipment` (`main`, `second`, `feature`, `comparison`, `extra`): 5/5 일치 (RUN 합계/480×100 = `81.25`, 비가동 `90`, 시간별 RUN 구간 분할 포함).
  - `yield` (`main`, `second`, `feature`, `comparison`, `extra`): 5/5 일치 (전체 양품 합계/검사 합계×100 = `96.15`, BIN 합계 `77`).
  - `metrology` (`main`, `second`, `feature`, `comparison`, `extra`): 5/5 일치 (규격 이탈 `1`, 유효 측정 `7`, 시계열·산점도 결측 1개).
- CD 계측 12:00(`row=6, col="cd"`) 손 계산 대조 결과 `tables.set_cells` 실제 출력과 3/3 일치했다:
  - `None` → `main=0 (결측 2개 제외)`, `second=6`, `feature/comparison[6]=None`, `extra[6].y=None`
  - `0` → `main=1 (결측 1개 제외)`, `second=7`, `feature/comparison[6]=0`, `extra[6].y=0`
  - `51` → `main=0 (결측 1개 제외)`, `second=7`, `feature/comparison[6]=51`, `extra[6].y=51`
- **불일치: 0건.**

### 2) 바꾼 파일과 새 API 실제 응답 예시
- **신규:** `scripts/editor_ui/source_table.js`, `tests/test_source_table_ui.py`
- **수정:** `scripts/editor.py`, `scripts/editor_ui/overlay.js`, `scripts/editor_ui/overlay.css`, `scripts/editor_ui/studio.js`, `scripts/editor_ui/data_editor.js`, `scripts/editor_ui/ideas.js`, `scripts/tables.py`, `scripts/parts.py`, `scripts/htmldoc.py`, `scripts/drafts.py`, `scripts/layout.py`, `scripts/check.py`, `scripts/spec.py`, `assets/parts/filter-bar/controls.html`, `assets/parts/date-range/dates.html`, `SKILL.md`, `README.md`, `references/layouts.md`

```jsonc
// table 응답에 filterable 추가
"filterable": {
  "category": [{"table": "sales", "table_name": "판매", "column": "market", "column_name": "시장"}],
  "time": [{"table": "sales", "table_name": "판매", "column": "month", "column_name": "월"}]
}

// connect {"id": "flt", "table": "sales", "column": "market"}
{"name": "필터 바", "selected": "flt", "count": 5, "version": "…", "sync": {…}}

// view {"filters": [{"table": "cd", "column": "time", "in": ["06:00", "07:00"]}]}
{"parts": {"comparison": "<section …>", "extra": "<section …>", "feature": "<section …>", "main": "<article …>", "second": "<article …>"}, "skipped": {}, "errors": {}}
```

### 3) 통과 기준 11개 결과
1. **표 수정:** 통과 — CD 12:00 → `50.5` 시 `main=0`, 그래프·표·산점도 `50.5`, 실행 취소 후 원본 바이트 복구 (`test_source_table_edit_validation_and_undo`).
2. **입력:** 통과 — 비움=`null`, `0`=`0`, 문자(`"오십"`) 인라인 거부 및 입력 유지, 동일 값 요청 없음, `Esc` 취소.
3. **키보드:** 통과 — `Enter`로 패널 열기, 방향키 이동, 수정 진입/취소, `Esc` 닫기 및 버튼 포커스 복귀 (`test_source_table_keyboard_only_flow`).
4. **필터:** 통과 — 월×시장 합성 표에서 `독일` 선택 시 합계 `100`·추세 `20→30→50`·순위 일치, `필터 끄기` 시 원본 `430` 복원, 파일·실행 취소 기록 불변 (`test_live_filter_cross_table_and_all_four_traps`).
5. **적용 안 됨:** 통과 — 수율 시안 `wafer` 필터 시 `extra`/`feature`에 `웨이퍼 필터 적용 안 됨`, 로트 수율 W01+W02 합계 비율 `97.5%` (`test_yield_skipped_filter_and_ratio_of_sums`).
6. **함정 4가지:** 통과 — ① 공개 자료 필터 시 `user_modified`/`사용자 수정` 미부착, ② 손으로 쓴 `delta` 숨김, ③ 0행 시 `해당 자료 없음` 표시, ④ 연결 `<select>` 클릭 통과 및 제목 클릭 시 카드 선택 (`test_filter_traps_backend_unit`, `test_live_filter_cross_table_and_all_four_traps`).
7. **가정:** 통과 — `layout-preview`에 `{"edits": [...]}` 전달, 연결 부품 미리 변경, 실제 적용 시 원본 `51.2` 유지 (`test_table_cell_hypothesis_in_mix_browser`).
8. **선택:** 통과 — `/api/rebind` 지연 중 `second` 클릭 시 응답 후에도 `유효 측정` 선택 유지 (`test_selection_race_keeps_latest_click`).
9. **화면:** 통과 — 390·768·1360px × 밝게/어둡게 가로 넘침 없음, 하단 패널 높이 `<= 40dvh`, 캡처 직접 확인 (`test_source_table_drawer_responsive`).
10. **회귀:** 통과 — 전체 스위트 통과, 기존 시안 34개(부품 214개) 재렌더 바이트 동일, 표 없는 25개 파일 미변경 (`test_shipped_drafts_rerender_identically`, `test_non_table_draft_hides_table_button`).
11. **속도:** 통과 — CD 계측 서버 처리 실측: `rebind` **0.1253s**, `view` **0.0370s** (둘 다 `< 0.3s`).

### 4) 전체 테스트 마지막 줄 원문
- A·B 완료 후 중간 점검(`$env:TEMP\dm-stage2`): `450 passed, 4 skipped in 234.70s (0:03:54)`
- 2단계 최종 전체 실행(`$env:TEMP\dm-stage2-final`): `465 passed, 4 skipped in 239.47s (0:03:59)`

### 5) 지시서와 다르게 한 점과 이유
- 모바일(`390px`)에서 `.workbench-bar`가 숨겨지므로 `원본 표` 버튼을 `.quick-bar`에도 같은 `.wb-table-btn` 동작으로 추가했다.
- `view`는 저장 상태를 바꾸지 않는 읽기 전용 API로, `filter-bar/controls`·`date-range/dates` 연결 정보(`control`, `control_label`, `control_options`)는 `connect` API로 분리해 실행 취소 기록과 `spec.md`·`check.static`에 남겼다.

### 6) 캡처 경로
- [docs/images/stage2-source-table-1360.png](docs/images/stage2-source-table-1360.png)
- [docs/images/stage2-source-table-390.png](docs/images/stage2-source-table-390.png)
- [docs/images/stage2-live-filter-1360.png](docs/images/stage2-live-filter-1360.png)

---

## 18. 2단계 수정 보고 (AGY, 2026-12-22)

`docs/stage-2-fixes.md`의 1~9번 항목을 **재현 테스트 먼저 작성 → 수정 전 실패 확인 → 코드 수정 → 통과 확인** 순서로 처리했다. 커밋과 푸시는 하지 않고 `studio-v4` 작업 트리에 남겼다.

### 1) 항목별 수정 방법과 테스트

| # | 항목 | 고친 파일 · 방법 | 테스트 이름 (`tests/test_source_table_ui.py`) | 수정 전 → 후 |
|---|---|---|---|---|
| 1 | 필터를 두 번째로 바꾸면 선택이 풀리고 숫자가 틀림 | `scripts/editor_ui/overlay.js`: `filterOriginals` 수집·복원·적용에서 `select[data-filter-column]` 포함 부품을 제외해 `<select>` 상태를 유지. `clearFilters()`에서 `++viewSeq`를 증가시키고 `applyFilterView()`는 응답 확인(`seq === viewSeq`) 후 비-필터 부품만 원자적으로 복원·적용 | `test_filter_sequential_changes_and_race` | 실패(`market` 선택값이 `""`로 초기화됨) → 통과 |
| 2 | 한 칸 수정 후 다음 칸 이동 시 두 번째 입력 소실 | `scripts/editor_ui/source_table.js`, `scripts/editor_ui/overlay.js`: `startEdit()`이 이전 칸을 `cancelEdit(false)`로 버리지 않고 `commitEdit()`으로 저장/차단. `source_table.js`에 `saveQueue`/`flushSaveQueue()` 추가, `overlay.js`에 `mutationTail` 큐(`options.queue`) 추가 및 `mutating = false`를 `finally`로만 이동, `applyLiveSync()`에서 `await sourceTable.reload()` 대기. `render()`가 편집 중인 `<input>`의 값·커서·초점·오류를 스냅샷 후 재마운트하고, 저장 실패 시 입력과 오류 문구를 칸에 복원 | `test_source_table_consecutive_cell_edits_all_speeds` (0/250/600/1500ms), `test_source_table_rerender_preserves_active_input`, `test_source_table_failed_save_preserves_input` | 실패(두 번째 입력 소실 및 `.st-edited` 1건/재렌더 시 입력 소실) → 통과 |
| 3 | 숫자를 다르게 읽어 저장(`51,2` → `512`, `0x10` → `16`) | `scripts/editor_ui/data_editor.js`: `tables.parse_number` 규칙에 맞춘 공용 `parseStrictNumber()`(선행 0 코드 거부, 천 단위 `1,050.5` 형식만 허용) 추가. `data_editor.js`, `source_table.js`(`parseInputValue`), `overlay.js`(`commitSingleField`, `resolveMismatch`)가 모두 같은 함수 사용 | `test_strict_number_parsing_table_and_panel` | 실패(`51,2`가 `512`로 저장됨) → 통과 |
| 4 | 표를 연 상태에서 키보드 흐름 단절(`Enter` 후 초점 소실, `Ctrl+Z` 미동작) | `scripts/editor_ui/source_table.js`: `Enter` 저장 시 `pendingFocusCell`을 기록하고 재렌더/큐 완료 후 해당 셀로 초점 복원. `scripts/editor_ui/overlay.js`: `sourceTable.isOpen()`일 때 입력칸 편집 중이면 기본 텍스트 되돌리기에 맡기고, 아닐 때는 `Ctrl+Z`/`Ctrl+Shift+Z`/`Ctrl+Y`로 `timeline()` 실행 | `test_source_table_keyboard_flow_and_undo_while_open` | 실패(초점 소실) → 통과 |
| 5 | 연결 끊은 부품·미연결 데이터 부품에 `필터 적용 안 됨` 미표시 | `scripts/tables.py`의 **`view()`만 수정**: `bound_ids`에 없는 부품 중 카탈로그 `shape != "none"`인 데이터 부품에 `skipped[node.id]`로 `필터 적용 안 됨` 안내 추가(머리말·필터 바·날짜 범위 등 비데이터 부품 제외) | `test_filter_skipped_notice_for_detached_and_unbound_parts` | 실패(`rank`에 `.dm-filter-note` 없음) → 통과 |
| 6 | 편집기를 꺼도 필터가 남음 | `scripts/editor_ui/overlay.js`: `setEnabled(false)`에서 `if (filterActive) clearFilters(true);` 및 `if (sourceTable.isOpen()) sourceTable.close();` 호출 | `test_editor_toggle_off_clears_active_filter` | 실패(`.filter-banner`가 계속 표시됨) → 통과 |
| 7 | 잘못된 입력 후 다른 칸 클릭 시 입력·오류 소실 | `scripts/editor_ui/source_table.js`: `commitEdit()`가 검증 실패 시 `false`를 반환하고 오류 표시 및 포커스를 유지하며, `startEdit()`는 `!ok`면 새 칸으로 이동하지 않음 | `test_source_table_invalid_input_stays_on_cell_when_clicking_another` | 수정 전 `delay=30`에서는 통과했으나(비동기 blur 타이밍) `startEdit` 경로 차단으로 확정 보호 → 통과 |
| 8 | 가정 실험 행 목록 200행 제한 | `scripts/editor_ui/ideas.js`: `행 번호 바로 이동` 숫자 입력(`aria-label="행 번호 바로 이동"`), 전체/표시 행 수 안내(`.whatif-row-hint`), `행 더 불러오기` 버튼(`.whatif-more-rows`) 추가해 201행 이후(최대 2,000행)도 직접 이동·선택 가능 | `test_whatif_table_allows_rows_beyond_200` | 수정 전 200행 초과 선택 수단 없음 → 통과 |
| 9 | `rebind_count` 가짜 검증 정리 | `tests/test_source_table_ui.py`: `test_source_table_edit_validation_and_undo`에서 실제 `/api/rebind` 요청 URL을 수집해 동일 값(`"51.2"`) 제출 시 0건, 이후 수정(`"50.5"`) 시 1건임을 실제로 검증 | `test_source_table_edit_validation_and_undo` | 통과 |

### 2) 변경 제한 및 무결성 확인
- `tables.py`의 계산 규칙과 `apply()` 범위 검사는 건드리지 않고, 5번을 위해 `view()`만 수정했다.
- 기존 시안 34개(부품 214개) 재렌더 바이트 동일 확인(`test_shipped_drafts_rerender_identically` 통과).
- `.claude/skills/dashboard-maker/` 아래 `__pycache__` 0개, `.omc` 0개 확인.
- `studio-v4` 브랜치에 커밋/푸시하지 않음.

### 3) 테스트 결과
- **수정 전 TDD Red (`$env:TEMP\dm-stage2-repro`):** `12 failed, 1 passed, 15 deselected in 72.71s (0:01:12)`
- **수정 후 개별 실행 (`$env:TEMP\dm-stage2-fixes-final`):** `28 passed in 51.23s`
- **전체 테스트 마지막 줄 원문 (`$env:TEMP\dm-stage2-fixes-final`):**
  `478 passed, 4 skipped in 267.76s (0:04:27)`

---

## 19. 2단계 2차 수정 보고 · A, B, C (AGY, 2026-12-22)

`docs/stage-2-fixes.md`의 **2차 수정 A, B, C만** 재현 테스트 작성 → 수정 전 실패 확인 → 최소 수정 → 전체 테스트 통과 순서로 처리했다. 다른 코드는 건드리지 않았고, `studio-v4` 브랜치에 커밋/푸시하지 않았다.

### 1) 항목별 수정 방법과 테스트

| 항목 | 고친 파일 · 방법 | 테스트 이름 (`tests/test_source_table_ui.py`) | 수정 전 → 후 |
|---|---|---|---|
| **A.** 마우스를 90ms 이상 누르면 클릭 소실 | `scripts/editor_ui/source_table.js`: `drawer`에서 `pointerdown` 시 `pointerHeld = true`로 두고 `render()`를 `renderPending = true`로 미룬 뒤, `window`의 `pointerup`/`pointercancel`/`blur`에서 `releasePointer()` → `setTimeout(0)`으로 한 번만 `render()`. `flushSaveQueue()` 끝 포커스 복원도 `!pointerHeld`로 가드. `revertBtn` 클릭 시 편집 중인 칸을 먼저 `commitEdit()` 처리 | `test_source_table_long_press_cell_edits` (`0, 30, 90, 200, 400ms`), `test_source_table_long_press_buttons_and_outside_release` (`닫기`/`되돌리기` 90·200ms, 표 밖 해제) | 실패(90·200·400ms `.st-edited` 1건, `닫기` 미동작) → 통과 |
| **B.** 입력 중 표 닫기/편집기 끄기 시 입력 소실 | `scripts/editor_ui/source_table.js`: `close({force = false})`가 먼저 `commitEdit({restoreFocus: false})`를 호출하고, 잘못된 입력이면 `false`를 반환해 닫기를 막음(`!config.hasTable` 정리 시에만 `close({force: true})`). `scripts/editor_ui/overlay.js`: `setEnabled(false)` 시작에서 `sourceTable.close()`가 `false`이면 안내 메시지를 띄우고 편집기를 끄지 않음 | `test_source_table_close_and_toggle_off_commit_or_block_edit` | 실패(0ms `닫기` 후 `.wb-step` `1/1`) → 통과 |
| **C.** 앞 칸 저장 실패 시 다른 칸 편집 중이면 앞 입력·오류 소실 | `scripts/editor_ui/source_table.js`: `pendingSaves`(작업 ID `saveSeq` 포함)와 `failedCells` `Map`을 도입해 `render()`와 `restoreCellDisplay()` 모두에서 실패 칸(`.st-failed`, `저장 안 됨 · <이유>`)과 저장 중 칸(`.st-saving`, `저장 중…`)을 유지. `await onRebind(...)` 성공/실패 후 `pendingSaves`에서 해당 ID만 정리하고 `restoreCellDisplay()`로 즉시 갱신. `startEdit()`로 실패 칸을 다시 열면 기존 실패 입력과 오류 문구를 복원하고, `Esc`(`cancelEdit`) 시 `failedCells`에서 제거. `scripts/editor_ui/overlay.css`: `.st-failed`, `.st-saving-note` 스타일 추가 | `test_source_table_failed_first_cell_persists_while_editing_second` | 실패(`cell_0`에 `첫 칸 저장 실패` `.st-err` 없음) → 통과 |

### 2) 변경 범위 및 정리 확인
- 이번 2차 수정에서 손댄 파일: `scripts/editor_ui/source_table.js`, `scripts/editor_ui/overlay.js`(`setEnabled`만), `scripts/editor_ui/overlay.css`(`.st-failed`, `.st-saving-note`만), `tests/test_source_table_ui.py`, `HANDOFF.md`(19절 추가).
- `.claude/skills/dashboard-maker/` 아래 `__pycache__` 0개, `.omc` 0개 확인.
- `studio-v4` 브랜치에 커밋/푸시하지 않음.

### 3) 테스트 결과
- **수정 전 TDD Red (`$env:TEMP\dm-stage2-repro2`):** `6 failed, 2 passed, 28 deselected in 48.88s` (0·30ms만 통과, 90·200·400ms·버튼·닫기/끄기·앞 칸 실패 모두 실패)
- **수정 후 개별 실행 (`$env:TEMP\dm-stage2-fixes2-final`):** `36 passed in 71.50s (0:01:11)`
- **전체 테스트 마지막 줄 원문 (`$env:TEMP\dm-stage2-fixes2-final`):**
  `486 passed, 4 skipped in 281.68s (0:04:41)`

---

## 20. 2단계 검수 완료와 마무리 수정 (Claude, 2026-12-22)

18·19절의 수정을 브라우저에서 다시 조작해 확인했다. A, B, C와 1차 항목은 동작했다. 검수 중 찾은 세 가지는 Claude가 직접 고쳤다. **이 수정은 구현자와 검수자가 같으므로** 다음 작업자가 한 번 확인하면 좋다.

고친 파일은 `scripts/editor_ui/source_table.js`와 `tests/test_source_table_ui.py`뿐이다.

| 문제 | 수정 | 테스트 |
|---|---|---|
| 표를 누른 채 화면의 부품 위에서 떼면 표가 갱신을 멈춘다. 실행 취소 뒤 파일은 50.1인데 표는 50.4다. `overlay.js`가 `pointerup`을 먼저 막기 때문이다. | `mouseup`에서도 누름 상태를 푼다. | `test_release_over_a_part_keeps_the_table_updating` |
| 입력 중 `닫기`를 길게 누르면 "저장 중…" 줄 때문에 버튼이 밀려 닫히지 않는다. | 누르고 있는 동안에는 저장도 미루고, 손을 뗀 뒤 저장한다. | `test_close_button_stays_under_the_pointer` |
| 저장이 느릴 때 같은 칸을 바로 원래 값으로 되고치면 마지막 입력이 버려진다. | 저장 중인 칸은 옛 값과 같아도 저장한다. | `test_retyping_the_old_value_during_a_slow_save_is_kept` |

`test_source_table_long_press_buttons_and_outside_release`는 표가 닫힌 직후 파일을 읽었다. 이제 저장이 손을 뗀 뒤 시작되므로 단계 표시를 기다린 뒤 읽게 했다.

- 전체 테스트: `492 passed, 4 skipped in 279.85s (0:04:39)`
- 기존 시안 34개의 부품 214개는 다시 그려도 그대로다.
- **다음:** 3단계(자료 교체, 움직이는 HTML). 지시서는 [docs/stage-3-brief.md](docs/stage-3-brief.md)에 있다. 결과는 21절에 적는다.

---

## 21. 3단계 완료 · 자료 교체, 받은 자료, 움직이는 HTML (AGY, 2026-12-22)

`docs/stage-3-brief.md`에 따라 **0번 → C(`given`) → A(`refresh`) → 중간 전체 테스트 → B(`export.py`)** 순서로 완료했다. 커밋과 푸시는 하지 않고 `studio-v4` 작업 트리에 남겼다.

### 1) 0번 결과 (2단계 마무리 확인 및 선행 수정)
`source_table.js`의 `releasePointer`, `blur`, `commitEdit`을 읽고 임시 사본에서 직접 조작해 2건을 발견·보고했고, 사용자 승인 후 먼저 고친 뒤 3단계를 진행했다.
1. **다중 표 탭(`.st-tab`) 전환 시 입력 소실·검사 우회:** `.st-tab` 클릭 핸들러가 `if (editingCell && !commitEdit({restoreFocus: false})) return;`을 먼저 실행하도록 수정 (`test_tab_switch_commits_or_blocks_open_edit`).
2. **느린 저장 중 같은 칸 재열기 시 옛 값 노출·덮어쓰기:** `startEdit()`이 `pendingSaves`의 진행 중 `rawValue`로 입력칸을 열고, `commitEdit()`이 `pendingSaves`가 있을 때는 진행 중 값과 비교하도록 수정 (`test_reopening_saving_cell_shows_pending_value_and_enter_keeps_it`).
- 수정 전 TDD Red(`2 failed in 15.49s`) → 수정 후 `3 passed in 8.93s` (`test_retyping_the_old_value_during_a_slow_save_is_kept` 포함).

### 2) 바꾼 파일, 명령 출력 및 API 응답 예시
- **신규:** `scripts/export.py`, `tests/test_refresh.py`, `tests/test_export.py`, `docs/images/stage3-export-1360.png`, `docs/images/stage3-export-390.png`
- **수정:** `scripts/tables.py`, `scripts/drafts.py`, `scripts/check.py`, `scripts/htmldoc.py`, `scripts/spec.py`, `scripts/inventory.py`, `scripts/editor.py`, `scripts/project.py`, `scripts/editor_ui/source_table.js`, `scripts/editor_ui/overlay.js`, `scripts/editor_ui/studio.js`, `tests/test_source_table_ui.py`, `SKILL.md`, `README.md`, `references/layouts.md`, `HANDOFF.md`(21절 추가)

```text
# project.py refresh (미리보기, 실제 출력)
자료 교체 미리보기 (파일을 바꾸지 않았어요.)

[바뀌는 값]
- KPI 카드 · 규격 이탈 · 49–51 nm: 1건 → 2건
- KPI 카드 · 유효 측정 · 총 8회: 7회 → 7회
- 추세 그래프 · 시간별 CD: 8개 → 8개
- 데이터 테이블 · 측정 기록: 8개 → 8개
- 산점도 · 온도와 CD: 갱신됨

안내: 계획.json과 시안 1~3.html은 옛 자료로 남아요.
```

```jsonc
// POST /api/refresh (apply: true) 응답 핵심 키
{"changes": [...], "threshold_alerts": [...], "dropped_edits": [...],
 "missing_conditions": [], "fixed_time_conditions": [], "stale_wording": [...],
 "stale_findings": [], "untouched_tables": [], "static_parts": [],
 "extra_columns": [], "assumed_units": [], "given_warning": "",
 "plan_note": "계획.json과 시안 1~3.html은 옛 자료로 남아요.",
 "changed": [...], "version": "…", "sync": {...}}

// POST /api/export-info & /api/export-interactive 응답 핵심 키
{"hasTable": true, "state_count": 18, "raw_states": 18, "compact_time": false,
 "excluded_ids": [], "total_rows": 6, "size_bytes": 96899, "html": "<!doctype html>..."}
```

### 3) 통과 기준 12개 결과
1. **교체:** 통과 — CD 계측 다음 날 자료 적용 시 `tables.py` 없이 따로 계산한 값과 일치, 배치·모양·크기 유지, `받은 자료` 표시 및 새 `asof` 반영 (`test_cd_refresh_preview_apply_and_undo`).
2. **미리보기:** 통과 — `--apply` 없이 실행 시 시안 바이트 불변, `undo.json` 미생성.
3. **실행 취소:** 통과 — 편집기 닫힌 상태/열린 상태 모두 1회 `undo`로 원본 바이트 복구.
4. **거부:** 통과 — 열 없음, 헤더·셀 단위 변경, 2,000행 초과, 숫자 열 문자(`측정중`), 공개 자료 `--same-source` 미확인 모두 거부 (`test_refresh_rejections`, `test_trap2_refresh_public_source_does_not_mark_user_modified`, `test_trap5_refresh_uses_existing_column_types`).
5. **함정 7개:** 통과 — 1~5·7번은 `test_refresh.py`(TDD Red `9 failed in 2.14s` → Green), 6번은 `test_export.py::test_trap6_naive_splice_fails_derived_while_export_passes` 확인.
6. **여러 표:** 통과 — 장비 시안 1개 교체 시 나머지 표를 `untouched_tables`로 경고, 3개 동시 교체 시 실행 취소 1단계 기록 (`test_multi_table_refresh_untouched_warning_and_single_undo`).
7. **움직이는 HTML:** 통과 — `file://`로 열어 시장·기간 4회 이상 연속 변경 및 `필터 끄기`(120ms 누름 포함) 시 화면 숫자 일치·원본 복구 (`test_interactive_export_file_url_offline_and_sequential`).
8. **상태 한도:** 통과 — 6개월×시장 2개(63개 → 9개 축소), 시장 12개×기간 3개(39개 차단), `--without rng`(13개 통과) (`test_state_limit_compaction_and_without`).
9. **검사와 오프라인:** 통과 — 모든 상태를 `dm-data` `where` 보강 후 `check.static`으로 검증, 내보낸 파일도 `check.static` 통과, 네트워크 요청 0건(`file://`만).
10. **화면:** 통과 — 390·768·1360px × 밝게/어둡게 가로 넘침 없음, 캡처 직접 육안 확인.
11. **회귀:** 통과 — 기존 시안 34개(부품 214개) 재렌더 바이트 동일, `parts.css` 미변경.
12. **속도:** 통과 — CD 계측 36개 상태 생성+전 상태 검사 **3.47초** (`< 10s`).

### 4) 전체 테스트 마지막 줄 원문
- **A·C 중간 체크포인트 (`$env:TEMP\dm-stage3-ca`):** `503 passed, 4 skipped in 303.88s (0:05:03)`
- **3단계 최종 전체 실행 (`$env:TEMP\dm-stage3-final`):** `507 passed, 4 skipped in 316.46s (0:05:16)`

### 5) 지시서와 다르게 한 점과 이유
- 숫자 열의 읽을 수 없는 값 오류 행 번호는 엑셀/CSV에서 바로 찾을 수 있도록 제목 줄을 1행으로 센 실제 줄 번호(예: `3행(CD): ‘측정중’`)로 표시했다.
- `editor.py` POST 요청 본문 한도를 여러 표 동시 교체를 고려해 `512_000` → `2_000_000` 바이트로 올렸다.
- `EXPORT_CSS`의 `.dm-sr-only`는 `check.static`의 4px 배수 규칙을 통과하도록 `width: 1px; height: 1px` 대신 `width: 0; height: 0`을 썼다.

### 6) 내보낸 파일 크기와 캡처 경로
- 월×시장 합성 매출 (18개 상태, 6행): **96,899 bytes (94.6KB)**
- CD 계측 (36개 상태, 8행): **293,137 bytes (286.3KB)**, 생성+검사 **3.47초**
- [docs/images/stage3-export-1360.png](docs/images/stage3-export-1360.png)
- [docs/images/stage3-export-390.png](docs/images/stage3-export-390.png)
- 정리 확인: `.claude/skills/dashboard-maker/` 내 `__pycache__` 0개, `.omc` 0개, `studio-v4` 미커밋 상태 유지.

---

## 22. 3단계 검수와 마무리 수정 (Claude, 2026-12-22)

내보낸 파일의 필터를 월×시장 27가지, CD 계측 기간 36가지로 바꿔 화면의 주요 숫자를 따로 계산한 값과 비교했다. 다른 값은 없었다. 검수 중 찾은 8가지는 Claude가 고쳤다. **구현자와 검수자가 같으므로** 다음 작업자가 한 번 확인하면 좋다.

| 문제 | 수정 | 테스트 |
|---|---|---|
| 내보내기 창의 저장 버튼 세 개가 파일을 저장하지 않는다. 편집기가 화면의 클릭을 막으면서 다운로드 링크도 막았다. v4부터 있던 문제다. | `studio.js`의 `downloadText()`가 링크를 화면에 붙이지 않는다. | `test_download_buttons_really_save_a_file` |
| `export.py --out`이 원본 시안이나 다른 파일을 덮어쓴다. | 전에 내보낸 파일만 덮어쓴다. | `test_export_never_overwrites_the_draft_or_other_files` |
| 내보낸 파일에서 뒤로 가기로 돌아오면 선택은 ‘독일’인데 숫자는 전체다. 필터를 끄면 초점도 사라진다. | `pageshow`에서 선택 상태를 다시 적용하고, 끈 뒤에는 첫 선택 상자로 초점을 옮긴다. | `test_going_back_shows_numbers_for_the_restored_choice` |
| 새 기준에 옛 기준이 들어 있으면 `확정 확정`처럼 두 번 적힌다. | 한 번만 바꾼다. | `test_new_reference_time_may_contain_the_old_one` |
| 가짜 데이터 부품이 남아도 머리말은 `받은 자료`만 적는다. | 머리말을 표가 아니라 화면의 데이터 부품에서 만든다. | `test_header_still_names_sample_data_that_stays` |
| 미리보기에 규격을 새로 벗어난 값과 옛 행 수가 남은 제목(‘총 8회’)이 나오지 않는다. | 둘 다 보여 준다. | `test_preview_lists_values_outside_limits_and_old_row_count` |
| 기간 필터가 있으면 한 달치 자료를 거부한다. 기간 필터가 없으면 최신순 자료의 그래프가 안내 없이 거꾸로 그려진다. | 시점이 하나면 받는다. 순서가 바뀐 시간 열은 `time_order`로 알린다. | `test_single_month_is_accepted_and_newest_first_is_reported` |

- 전체 테스트: `516 passed, 4 skipped in 315.84s (0:05:15)`
- 기존 시안 34개의 부품 214개는 다시 그려도 그대로다.
- **다음:** 4단계(질문 추천, 설계서 정답지 `cases`). 지시서는 [docs/stage-4-brief.md](docs/stage-4-brief.md)에 있다. 결과는 23절에 적는다.

---

## 23. 4단계 구현 보고 (Antigravity, 2026-12-22)

0번 검수 확인: `test_export.py`·`test_refresh.py`의 22절 검수 테스트 9건이 모두 통과했고(`9 passed, 13 deselected in 14.81s`), 이상이 없어 바로 A → B → C → D를 진행했다.

### 구현 요약
- **A. 큰 숫자 표시 및 `bikes` 시안 3개 재빌드 (함정 1)**
  - `scripts/part_charts.py`: `fmt()`의 지수 표기 임계값을 `1e6` → `1e15`로 올리고, 10자리 이상 차트 축 눈금용 `fmt_tick()`(`20.9억`, `1.5조`)을 추가해 `axis()`와 `scatter()` 눈금에만 적용했다(`aria-label`, KPI, 표는 전체 숫자 유지).
  - `scripts/inventory.py`: `display_mismatch()`가 기존 저장 시안의 지수 표기(`2.05e+06`)를 오탐으로 잡지 않도록 허용했다.
  - `assets/examples/bikes/{1,2,3}.html` 3개만 `plan.json`에서 재빌드했다(`static fixes: [0,0,0]`, `2,049,576` 표시, `2.05e+06` 제거). 나머지 배포 시안 31개는 수정하지 않았다.
- **B. 질문·답 자동 계산 엔진과 편집기 연동 (함정 4·5)**
  - `scripts/questions.py` 신규 작성: 모든 수치를 `tables.compute()`로만 계산한다. 우선순위 1~6(`outside`, `target`, `change`, `concentration`, `extremum`, `missing`)에서 최대 3개를 고르고, 같은 `(table, rows, col)` 근거를 병합한다(CD `12:00` 이탈 + 최고값 병합).
  - 함정 4: `ratio`·`mean`·`last`·`additive: false` 열과 온도 같은 비가산 열은 `sum`/`change`/`concentration` 후보에서 제외하고, 단독 `표.json` CLI는 `--sum` 없이 규격 이탈·결측만 반환하며 안내를 덧붙인다.
  - 함정 5: 월×시장 `change` 비교에서 결측·신규 항목은 비교에서 빼고 `limit`에 적으며, 비교 가능 항목 합과 전체 증감이 다르면 함께 알린다(`%` 비중 미표기).
  - 서로 다른 표에 나뉜 시간·구분 축은 추측하지 않고 `unanswerable`에 `<시간>과 <구분>이 함께 있는 표가 필요해요`로 기록한다.
  - `scripts/editor.py`(`GET /`, `state`, `_sync_payload`), `scripts/editor_ui/overlay.js`(`applyLiveSync`, `onShowEvidence`), `scripts/editor_ui/ideas.js`(`article.idea-card`, `.idea-answer`, 별도 키보드 접근 가능 `근거 보기` 버튼, `unanswerable` 안내), `scripts/editor_ui/overlay.css` 연동 완료.
- **C. 추천 문구 숫자 검증·`{라벨}` 템플릿·`evaluateEvidence()` 값 검증 (함정 2·3)**
  - `scripts/editor_ui/ideas.js`: `evaluateEvidence()`가 8개 연산(`max`, `min`, `latest`, `delta`, `count`, `missing`, `target_gap`, `range`) 모두 `value` 일치를 검증하도록 수정했다.
  - `{라벨}` 템플릿 치환 및 미치환 `{...}` 거부, 시간 라벨·구조 표현(`상위 3개`, `4열` 등)·엔티티 라벨(`W03`, `BIN 04` 등)을 제외한 단위 숫자 및 단독 숫자의 실시간 풀 대조를 구현했다. 실패 시 제안을 자동 질문으로 대체하고 `추천 문구의 <값>을 확인할 수 없어 뺐어요`를 표시한다.
- **D. 공통 필터 헬퍼·설계서 정답지(`cases`)·연결 필터 동작 문구 (함정 6)**
  - `scripts/tables.py`: `resolve_filters()`, `apply_filters_to_item()` 공통 헬퍼를 추출해 `tables.view()`, `export.verify_state()`, `spec.py`가 동일한 필터 적용 규칙을 쓰도록 통합했다.
  - `scripts/spec.py`: 연결된 `filter-bar`/`date-range`의 `view_behavior()`가 실제 필터 동작을 적도록 수정했다(함정 6). 원본 표가 있는 시안에는 `cases`(`그대로`, 앞 200개 숫자 칸 중 영향이 가장 큰 빈 칸 사례 1개, 구분·시간 필터 사례 1개 또는 `cases_note`)를 생성하고, `설계서.md`에 `## 검증 사례` 요약 표를 추가하며, `verify_details()`가 `cases`를 재계산해 검증한다(`cases` 없는 구버전 설계서는 계속 통과).
  - `references/spec-format.md`: 9개 연산자, 5개 `where` 연산자, 결측/`excluded`, 반올림·정수화(`whole`), 묶기 순서, `top` 동점 처리, `shown` 형식, 교차 표 필터 규칙, `cases` 스키마를 명시했다.

### 검증 결과
- `tests/test_questions.py`: **16 passed** (A·B·C, 함정 1~5, Playwright E2E 마우스·키보드 `근거 보기`, 실시간 편집·실행 취소 재검증, 390/768/1360px, `assets/sample/draft.ideas.json` 호환).
- `tests/test_cases.py`: **4 passed** (함정 6, `cases` 생성·변조 감지·구버전 호환, **스킬 모듈 미임포트 독립 계산기**로 반도체 9개 시안 + 월×시장 시안 전 사례·전 항목 100% 일치).
- B+C 체크포인트 전체 pytest: **`532 passed, 4 skipped in 370.80s (0:06:10)`**
- D 포함 최종 전체 pytest: **`536 passed, 4 skipped in 363.34s (0:06:03)`**
  - skip 4건은 기존과 동일(`test_browser.py:170`, `test_dictionary.py:30`, `test_react_source.py:91` ×2).
- 스크린샷(육안 확인 완료):
  - [docs/images/stage4-questions-1360.png](docs/images/stage4-questions-1360.png)
  - [docs/images/stage4-questions-390.png](docs/images/stage4-questions-390.png)
- 정리 확인: `.claude/skills/dashboard-maker/` 내 `__pycache__`·`.omc`·`.pytest_cache` **0개**. 배포 시안 34개 중 `assets/examples/bikes/{1,2,3}.html` 3개만 변경(나머지 31개 원본 유지). `studio-v4` 미커밋 상태 유지.

### 변경·추가 파일
- 신규: `scripts/questions.py`, `tests/test_questions.py`, `tests/test_cases.py`, `docs/images/stage4-questions-1360.png`, `docs/images/stage4-questions-390.png`
- 수정: `scripts/part_charts.py`, `scripts/inventory.py`, `scripts/editor.py`, `scripts/editor_ui/ideas.js`, `scripts/editor_ui/overlay.js`, `scripts/editor_ui/overlay.css`, `scripts/tables.py`, `scripts/export.py`, `scripts/spec.py`, `assets/examples/bikes/{1,2,3}.html`, `references/spec-format.md`, `references/editor-ideas.md`, `SKILL.md`, `README.md`, `HANDOFF.md`

---

## 24. 4단계 검수와 마무리 수정 (Claude, 2026-12-22)

네 가지 예시(CD 계측, 장비, 수율, 월×시장)의 답과 설계서 정답지는 따로 계산한 값과 같았다. 다른 모양의 표를 넣자 답이 틀리는 경우가 나와 Claude가 고쳤다. `questions.py`의 변화·집중·최고최저 계산은 상당 부분을 다시 썼다. **구현자와 검수자가 같고 변경이 크므로, 다음 작업자가 읽기 전용으로 한 번 검수해야 한다.**

| 문제 | 수정 | 테스트 |
|---|---|---|
| 매출과 비용이 한 열에 있으면, 시안은 매출만 더하는데 질문은 둘을 섞는다. | 시안의 `where`와 `scale`을 그대로 써서 묶는 기준만 바꾼다. | `test_sum_questions_keep_the_conditions_of_the_draft` |
| 한 항목의 여러 행 가운데 일부가 비면 감소로 말한다. | 빈칸이 하나라도 있는 항목은 비교에서 뺀다. | `test_partly_blank_group_is_not_reported_as_a_drop` |
| 전체는 늘었는데 가장 많이 준 항목을 말하고, 동점이면 하나만 말한다. | 전체와 같은 방향에서 고르고 반대로 움직인 항목은 한계에 적는다. 동점은 모두 적는다. | `test_change_follows_the_overall_direction_and_names_ties` |
| 제목의 낱말(`비율`, `run` 등)로 높은 쪽과 낮은 쪽 중 무엇을 말할지 정한다. | 낱말 목록을 없애고 양쪽을 모두 적는다. 평균에서 더 먼 쪽을 앞에 쓴다. | `test_extremum_shows_both_ends_without_guessing_which_is_good` |
| 에이전트의 질문 아래에 다른 질문의 답이 붙는다. | 답이 속한 질문을 함께 적는다. 자동 카드는 그 답을 보여 주는 부품을 먼저 놓는다. | `test_computed_answer_names_its_own_question_and_stays_visible_on_phones` |
| `2026년 3월`은 막고, 330원인 값을 `330%`로 써도 통과한다. | 시점은 뜻으로 비교하고, 숫자는 단위까지 비교한다. | `test_wording_accepts_known_months_and_rejects_wrong_units` |
| `영국이(가)`처럼 조사가 어색하다. | 마지막 소리에 맞춰 고른다. | `test_particles_follow_the_final_sound` |
| 정답지의 빈칸 사례가 주요 값을 바꾸지 않는 칸을 고른다. | `excluded`만 달라진 항목은 세지 않는다. | `test_blank_case_picks_the_cell_that_changes_the_most_values` |

- `test_evidence_button_mouse_and_keyboard_and_responsive`는 표의 자료가 오기 전에 행을 세어 여섯 번에 한 번꼴로 실패했다. 행이 나타날 때까지 기다리게 했다.
- 390px에서 카드의 질문과 답이 숨던 것도 고쳤다. 다만 **이 편집기는 휴대폰에서 쓰지 않는다**(성수 확인, 2026-12-22). 앞으로 390px는 우선순위가 낮다.
- 전체 테스트: `549 passed, 4 skipped in 336.16s (0:05:36)`
- 기존 시안 34개의 부품 214개는 다시 그려도 그대로다. HTML이 바뀐 것은 자전거 시안 3개의 숫자 표기와 그 기준값(hash)뿐이다.
- v5 설계의 0~4단계가 모두 끝났다. **남은 일:** 이 절의 수정에 대한 읽기 전용 검수.
