# 다른 화면에서 고르고 메모하기

기존 HTML 파일이나 실행 중인 화면 주소를 사용자가 특정했을 때 읽습니다. 앱 주소가 필요하면 먼저 사용자에게 어떤 화면인지 확인합니다. 편집기는 로컬에서 어느 요소인지 고르게 하고, 원래 화면에 편집기 코드를 넣지 않습니다. 로그인 화면은 사용자에게 편집기가 연 창에서 직접 로그인하게 합니다.

[추천 시안과 시안 믹스](editor-ideas.md)에 따라 에이전트 제안을 준비했다면 먼저 `--inspect`로 화면에 보이는 표와 숫자 요약을 로컬에서 확인하고, 실행 명령에 `--ideas "$폴더/화면.ideas.json"`을 추가합니다. 분석은 최대 36개 영역과 표마다 첫 100행까지만 읽으며, 비밀번호 폼이 있는 화면과 `input`/`textarea`/`select`/`[contenteditable]`/`[role=textbox]`의 값은 읽지 않습니다. 추천 배치를 메모 초안으로 넘기기 전에 화면 데이터가 바뀌었으면 다시 분석합니다.

~~~powershell
python "$명령/screen.py" "$폴더/화면.html" --inspect
python "$명령/screen.py" "$폴더/화면.html" --out "$폴더"
python "$명령/screen.py" 'http://localhost:3000' --source "$코드" --out "$폴더"
python "$명령/notes.py" list "$폴더" --json
python "$명령/notes.py" locate n1 --source "$코드" --at "$폴더"
~~~

고른 요소의 화면 자리, 보이는 글자, 찾는 경로, 캡처를 같이 확인합니다. “하나로 좁힐 수 없음”이 나오거나 후보가 여러 개면 수정 전에 사용자에게 화면에서 다시 클릭해 달라고 합니다. 편집기에서 바꿔 본 모양은 미리보기입니다. 실제 적용은 원출처의 해당 줄을 찾고 범위를 검사한 뒤에만 합니다.

~~~powershell
python "$명령/notes.py" begin --source "$코드" --files '화면파일:18-24'
# 앞에서 확인한 파일과 줄만 편집한다.
python "$명령/notes.py" check --source "$코드" --files
python "$명령/notes.py" done n1 --at "$폴더"
~~~

다른 화면 모드에 필요한 브라우저가 없는 경우 설치하지 말고 어떤 기능을 열 수 없었는지 알립니다. 화면 내용, 메모, 캡처는 외부에 보내지 않습니다.
