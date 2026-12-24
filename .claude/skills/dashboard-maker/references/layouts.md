# 계획과 배치

[장비 상태 계획 예시](../assets/sample/장비%20상태%20계획.json)를 복사해 실제 목적에 맞춰 씁니다.

| 배치 이름 | 넓은 화면에서의 구성 |
|---|---|
| `numbers` | 6열. 숫자 상자를 윗줄에 2열씩 두고 다음 줄에서 넓은 그래프와 작은 목록을 읽습니다. |
| `menu` | 6열 중 왼쪽 두 열은 각각 최대 124px. 메뉴를 여러 행에 걸치고 오른쪽에서 본문을 읽습니다. |
| `issues` | 6열. 이상 목록을 화면 앞쪽에 4열로 두고, 오른쪽의 2열에서 숫자를 읽습니다. |
| `wall` | 같은 폭의 4열. 멀리서 먼저 읽을 상태를 크게 두고 숫자와 상태가 보이는 칸을 나란히 둡니다. |
| `focus` | 6열 중 오른쪽 두 열은 각각 최대 144px. 그래프를 4열 이상 넓게 놓고 옆에서 비교할 숫자와 목록을 읽습니다. |
| `table` | 4열. 넓은 표를 상단 4열에 놓고 아래에 요약이나 경고를 작게 둡니다. |

부품을 읽는 순서대로 적으면 빈칸에 차례로 놓입니다. 헤더는 보통 전체 열을 씁니다. 폭 720px 이하에서는 같은 순서로 한 열에 놓입니다. 세 시안의 배치를 서로 다르게 고르고, 실질적으로 부품을 옮기거나 크기를 달리합니다. 너비를 12칸으로 환산해 종류별로 차지하는 칸을 두 시안씩 비교합니다. 달라지는 칸이 30% 미만이면 계획을 다시 잡습니다.

분위기는 `cool`(서늘한 중간색·청록), `warm`(따뜻한 중간색·주황갈색), `ink`(푸른 중간색·남색) 중 고릅니다. 간격은 `compact`, `standard`, `airy` 중 고릅니다.

## 계획 파일의 항목

- 최상위 `name`, `purpose`, `viewer`, `screen`은 화면 이름과 목적, 보는 사람, 어디에 표시하는지입니다. `direction`에는 `product`, `character`, `world`, `moments`, `signature` 다섯 줄을 적습니다.
- `data` 아래에 항목마다 짧은 키를 정하고 `name`, `unit`, `asof`, `shape`, `sample`, `target` 또는 `limits`를 기록합니다. 기준 시간은 “12월 16일 09:00”처럼 적고 목표가 없으면 `null`을 씁니다. 값이 없는 측정도 `null`입니다.
- `shape`이 `single`이면 `sample` 안에 `value`를 씁니다. `series`이면 `series` 목록에 `label`과 `value`를 씁니다. `rows`, `matrix`, `points`, `events`는 해당 이름으로 목록을 넣습니다. 부품의 형식과 모양은 `assets/parts/<kind>/kind.json`에서 확인합니다.
- 원본 표가 있으면 `sample`을 직접 쓰지 말고 아래 ‘원본 표에서 계산하기’를 따릅니다.
- `drafts`는 세 항목입니다. 각 항목에 `name`, `layout`, `mood`, `density`, `difference`, `good`, `tradeoff`, `parts`를 씁니다.
- 각 부품에 `id`, `kind`, `variant`, `slot`, `size`의 `columns`와 `rows`, `data`의 항목 키, `reason`을 적습니다. 데이터를 쓰지 않는 머리말이나 메뉴의 `data`는 `null`입니다. 제목 등을 바꾸려면 `fields`에 해당 값을 넣습니다. 세 시안은 공통 항목을 모두 보여야 합니다.

## 원본 표에서 계산하기

사용자가 CSV나 엑셀 표를 건넸거나 여러 숫자가 같은 자료에서 나온다면 표를 한 번만 넣고 숫자는 계산하게 합니다. 한 칸을 고치면 관련 부품이 함께 바뀝니다. [CD 계측 계획](../assets/semiconductor/metrology/plan.json)이 예시입니다.

~~~powershell
python "$명령/tables.py" import "$폴더/측정.csv" --grain '시각별 측정 1회' --asof '12월 16일 06:00~13:00' --out "$폴더/표.json"
python "$명령/tables.py" import "$폴더/판매.csv" --grain '월과 시장별 합계' --asof '2026년 1~11월' --by 월 시장 --sum 금액 --out "$폴더/표.json"
python "$명령/tables.py" show "$폴더/시안.html"
python "$명령/tables.py" set "$폴더/시안.html" cd 7 CD 50.5
~~~

- 가져온 JSON을 계획의 `tables` 아래에 짧은 이름으로 넣습니다. 열의 종류(`time`, `category`, `number`)와 단위가 맞는지 사용자와 확인합니다. 규격은 숫자 열의 `limits`에 `lower`와 `upper`로 적습니다. 공개 자료의 `source`는 표에 적습니다.
- 표는 2,000행, 200KB까지입니다. 더 크면 `--by`와 `--sum`으로 필요한 열만 묶습니다. 이름, 연락처, 고객 번호로 보이는 열은 자동으로 빼고 알려 줍니다. 꼭 필요하고 사용자가 동의했을 때만 `--keep`을 씁니다.
- 고유 고객 수처럼 다시 더하면 틀리는 열에는 `"additive": false`를 적습니다.
- 데이터 항목에는 `sample` 대신 `compute`를 씁니다. `table`과, 모양에 따라 `measure`, `by`, `across`, `x`·`y`, `start`·`end`·`label`, `where`, `top`을 적습니다.

| 계산 `op` | 뜻 |
|---|---|
| `sum` `mean` `min` `max` | 합계, 평균, 최솟값, 최댓값 |
| `last` | 시간 순서의 마지막 값. 순서가 확인된 시간 열이 필요합니다. |
| `rows` `valid` | 행 수, 값이 있는 행 수 |
| `outside` | 열의 `limits`를 벗어난 행 수 |
| `ratio` | `num` ÷ `den`. 수율 같은 비율은 평균 내지 말고 이것을 씁니다. 빈칸은 `num`과 `den`에서 따로 뺍니다. |

~~~json
"yield": {"name": "로트 수율", "unit": "%", "shape": "single", "target": null, "asof": "14:00 검사 종료",
  "compute": {"table": "wafer", "measure": {"op": "ratio", "blank": "pair", "scale": 100,
    "num": {"op": "sum", "col": "passed"}, "den": {"op": "sum", "col": "tested"}}}}
~~~

`"blank": "pair"`는 양품과 검사 중 하나라도 빈 행을 양쪽 합계에서 함께 뺍니다. 수율처럼 분자가 분모의 일부인 비율에 적습니다. 적지 않으면 검사 수만 빈 웨이퍼의 양품이 분자에 남아 100%를 넘을 수 있습니다. 가동률처럼 분자나 분모에 조건이 따로 있는 비율에는 쓸 수 없습니다.

`--by`와 `--sum`으로 미리 묶으면 빈칸이 합계에 묻혀 짝을 가릴 수 없습니다. 자료를 교체할 때 묶음 안에 빈칸이 있으면 도구가 멈춥니다. 처음 `tables.py import`로 묶을 때는 막지 않으므로, 수율에 쓸 열에 빈칸이 있으면 묶지 않고 넣습니다.

조건은 `"where": [["state", "=", "RUN"]]`처럼 적고 `=`, `!=`, `in`, `>=`, `<=`를 쓸 수 있습니다. 직전과 비교하는 문구는 `last` 계산에 `"compare": "previous"`를 적으면 코드가 만듭니다. 이 규칙으로 만들 수 없는 값은 계산한 표를 하나 더 넣고 `grain`에 만든 방법을 적습니다. 표에 없는 조합(예: 월 합계와 시장 합계만으로 월×시장)을 추정해서 채우지 않습니다.

### 필터 부품 연결 (`control`)

`filter-bar/controls`(구분 열)와 `date-range/dates`(시간 순서가 확인된 시간 열)에는 `data` 대신 `control`을 적을 수 있습니다.

~~~json
{"id": "flt", "kind": "filter-bar", "variant": "controls", "size": {"columns": 3, "rows": 1},
 "slot": "2행 1열", "data": null, "control": {"table": "sales", "column": "market"}, "reason": "시장 필터"}
~~~

편집기에서 선택지를 바꾸면 `view` API가 메모리에서만 다시 계산하며 파일과 실행 취소 기록은 바뀌지 않습니다. 다른 표에는 이름과 종류가 같은 열이 있을 때만 적용되고, 없으면 부품에 적용 안 됨 안내가 표시됩니다.

### 자료 교체 (`refresh`), 받은 자료 (`given`), 움직이는 HTML (`export.py`)

~~~powershell
python "$명령/tables.py" import "$폴더/측정.csv" --grain '시각별 측정 1회' --asof '12월 17일' --given --out "$폴더/표.json"
python "$명령/project.py" refresh "$폴더/새자료.csv" --asof '12월 17일 06:00~13:00' --given
python "$명령/project.py" refresh "$폴더/새자료.csv" --asof '12월 17일 06:00~13:00' --given --apply
python "$명령/export.py" "$폴더/시안.html" --out "$폴더/움직이는 시안.html"
~~~

- **받은 자료(`given: true`)**: 공개 자료(`source`)가 아니면서 사용자가 건넨 실제 자료는 `--given`으로 표시해 기준 줄에 `받은 자료`를 적습니다. `source`와 `given`은 함께 쓸 수 없습니다.
- **자료 교체(`refresh`)**: 기존 열의 `key`·종류·단위·규격·`additive`를 유지한 채 새 CSV를 읽고, 미리보기로 바뀌는 값·목표/규격 변화·버려지는 손 수정·없는 조건 값을 확인한 뒤 `--apply`로 한 단계에 적용합니다(실행 취소 한 번으로 복원).
- **움직이는 HTML(`export.py`)**: 연결된 필터 조합(최대 36개, 초과 시 기간을 `앞 절반`/`뒤 절반`으로 축소)을 `tables.view()`로 미리 그려 `<script id="dm-views" type="application/json">`에 넣습니다. 각 상태는 `dm-data`에 같은 `where` 조건을 더해 `check.static`으로 검사하며, 완성 파일이 5MB를 넘거나 검사에 실패하면 멈춥니다.
