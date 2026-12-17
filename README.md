# dashboard-maker

[![설치 확인](https://github.com/gitsungsu/dashboard-maker/actions/workflows/install-check.yml/badge.svg)](https://github.com/gitsungsu/dashboard-maker/actions/workflows/install-check.yml)

한국어로 대시보드 시안을 만들고, 화면에서 부품을 클릭해 바꾸는 Claude Code 스킬입니다.

![편집기에서 부품을 고르고 바꾸는 모습](docs/images/editor-demo.gif)

시안 3개를 나란히 보고 하나를 고른 뒤, 부품을 누르면 그 부품만 바뀝니다. 고른 부품 밖이 한 글자라도 바뀌면 적용하지 않고 되돌립니다. 마지막에는 확정한 시안과 설계서를 남깁니다.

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
| "에디터 켜줘" | 지금 단계의 화면을 편집기로 엽니다 |
| "메모 적용해줘" | 메모를 단 부품만 고칩니다 |
| "확정해줘", "설계서 뽑아줘" | 확정 시안과 설계서를 남깁니다 |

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

GitHub에는 용어 데이터 원본 파일을 올리지 않았습니다. 그래서 그 파일을 비교하는 테스트 1개는 건너뜁니다. 저장소를 새로 내려받아 실행하면 287개가 통과하고 4개는 건너뜁니다.

## 출처

- [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (@heydamir), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 화면 디자인과 한글 화면 규칙을 가져와 줄이고 대시보드에 맞게 바꿨습니다.
- [ppt-master](https://github.com/hugohe3/ppt-master), MIT. 브라우저 편집과 메모 흐름을 참고했습니다. 코드는 가져오지 않았습니다.

자세한 내용은 [NOTICE.md](.claude/skills/dashboard-maker/assets/NOTICE.md)를 보세요.

## 라이선스

아직 정하지 않았습니다.
