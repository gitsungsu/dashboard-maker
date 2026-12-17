import copy
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import check
import drafts
import editor
import notes
import project
import spec
from htmldoc import Document, atomic, edit, read
from test_browser import page


ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "assets" / "sample" / "장비 상태 계획.json"


@pytest.fixture
def plan():
    return json.loads(read(PLAN))


@pytest.fixture
def work(tmp_path):
    command = lambda *args: project.main(list(args), cwd=tmp_path)
    assert command("new", "교대 장비") == 0
    return command, tmp_path / project.ROOT / "교대 장비"


@pytest.fixture
def built(work):
    command, folder = work
    assert command("build", str(PLAN)) == 0
    return command, folder


def test_plan_differs_and_uses_same_data(plan):
    assert drafts.validate(plan) == plan
    a, b, c = plan["drafts"]
    assert drafts.layout_difference(a, a) == 0
    for x, y in ((a, b), (a, c), (b, c)):
        assert drafts.layout_difference(x, y) >= .30
        assert drafts.layout_difference(x, y) == drafts.layout_difference(y, x)
    bad = copy.deepcopy(plan)
    bad["drafts"][1]["layout"] = "numbers"
    with pytest.raises(ValueError, match="서로 다른 배치"):
        drafts.validate(bad)
    bad["drafts"][1] = {**copy.deepcopy(a), "layout": "issues", "mood": "warm"}
    with pytest.raises(ValueError, match="너무 비슷"):
        drafts.validate(bad)
    bad = copy.deepcopy(plan)
    bad["drafts"][0]["parts"][1]["size"]["columns"] = 7
    with pytest.raises(ValueError, match="칸 수"):
        drafts.validate(bad)
    bad = copy.deepcopy(plan)
    bad["drafts"][0]["parts"] = a["parts"][:-1]
    with pytest.raises(ValueError, match="공통"):
        drafts.validate(bad)
    bad = copy.deepcopy(plan)
    bad["data"]["history"]["sample"] = {"value": 1}
    with pytest.raises(ValueError, match="형식"):
        drafts.validate(bad)


def test_palettes_have_readable_text():
    for light, dark, _ in drafts.MOODS.values():
        for palette in (light, dark):
            bg, surface, ink, muted, _, accent, accent_text = [bytes.fromhex(s) for s in palette]
            for paper in (bg, surface):
                for foreground in (ink, muted, accent):
                    assert check.contrast(paper, foreground) >= 4.5
            assert check.contrast(accent, accent_text) >= 4.5


@pytest.mark.parametrize("name", ["../다른곳", "C:경로", "COM1.txt", "NUL", "끝.", "상태/교대"])
def test_invalid_windows_name(tmp_path, name):
    assert project.main(["new", name], cwd=tmp_path) == 1
    assert not list(tmp_path.iterdir())


def test_project_order_and_editor_routes(work, monkeypatch, capsys):
    cmd, folder = work
    calls = []
    monkeypatch.setattr(editor, "main", lambda a: calls.append(a))
    assert cmd("status") == 0
    assert cmd("compare") == cmd("choose", "2") == cmd("confirm") == 1
    assert cmd("edit") == 2
    assert cmd("build", str(PLAN)) == 0
    assert cmd("edit") == 2
    assert "1번, 2번, 3번" in capsys.readouterr().out
    assert cmd("edit", "3", "--project", "교대 장비") == 0
    assert calls[-1][:2] == ["open", str(folder / "시안 3.html")]
    assert cmd("confirm") == 1
    assert cmd("choose", "2") == 0
    assert cmd("edit", "1") == 0
    assert calls[-1][:2] == ["open", str(folder / "시안.html")]
    assert all((folder / project.draft_name(n)).is_file() for n in (1, 2, 3))


def test_rebuild_and_rechoose_preserve_edits(built):
    cmd, folder = built
    draft = folder / "시안 2.html"
    original = read(draft)
    changed, _ = edit(original, "set_field", "alerts", field="title", value="오늘 먼저 확인할 장비")
    atomic(draft, changed)
    assert cmd("build", str(PLAN)) == 0
    assert read(folder / "시안 2 보관 1.html") == changed
    assert read(draft) == original
    assert cmd("choose", "2") == 0
    atomic(folder / project.CHOSEN, changed)
    assert cmd("choose", "3") == 0
    assert read(folder / "시안 보관 1.html") == changed
    assert read(folder / project.CHOSEN) == read(folder / "시안 3.html")


def test_compare_file_and_responsive_previews(built, page, monkeypatch):
    cmd, folder = built
    opened = []
    monkeypatch.setattr(project.webbrowser, "open", lambda url: opened.append(url) or True)
    assert cmd("compare", "--open") == 0
    url, = opened
    assert url.startswith("file:")
    for width in (1360, 390):
        page.set_viewport_size({"width": width, "height": 850})
        page.goto(url)
        assert page.locator("iframe").count() == 3
        frames = page.frames[1:]
        for child in frames:
            assert child.locator("h1").inner_text() == "장비 상태 대시보드"
            assert child.url.startswith("file:")
        assert page.get_by_role("link", name="큰 화면으로 보기").count() == 3
        assert "마음에 드는 번호" in page.locator("body").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == width
        positions = [c.bounding_box() for c in page.locator("article").all()]
        if width == 390:
            assert positions[0]["x"] == positions[1]["x"] and positions[0]["y"] < positions[1]["y"]
            assert all(frame.evaluate("devicePixelRatio * innerWidth") >= 320 for frame in frames)
        else:
            assert positions[0]["x"] < positions[1]["x"] < positions[2]["x"]



@pytest.mark.parametrize("subject", [
    None,
    ("고객 지원", "문의 처리율", "진행 중 문의", "대기 문의", "시간별 처리율",
     ("환불 문의", "배송 문의", "계정 문의"), ("전화", "채팅", "메일"), "건"),
    ("도서관 운영", "좌석 이용률", "대출 권수", "반납 권수", "시간별 이용률",
     ("반납 지연", "예약 만료", "좌석 점검"), ("문학", "인문", "과학"), "권"),
    ("온실 환경", "센서 지수", "운영 중 센서", "정지 센서", "시간별 습도",
     ("환기 확인", "관수 확인", "온도 확인"), ("북쪽", "중앙", "남쪽"), "대"),
])
def test_all_drafts_pass_checker(work, plan, subject):
    cmd, folder = work
    plan_file = PLAN
    if subject:
        name, rate, active, pending, history, alerts, groups, unit = subject
        plan.update(name=name, purpose=f"{name} 현황을 보고 확인할 항목을 골라요.")
        data = plan["data"]
        for key, label, units in (
            ("uptime", rate, "단위 없음" if name == "온실 환경" else "%"),
            ("running", active, unit), ("stopped", pending, unit), ("history", history, "%"),
            ("alerts", "확인할 항목", "단위 남음"), ("areas", "항목별 이용 현황", unit),
        ):
            data[key].update(name=label, unit=units, asof="2026-12-17 11:30")
        for key, labels in (("alerts", alerts), ("areas", groups)):
            for item, label in zip(data[key]["sample"]["series"], labels):
                item["label"] = label
        for draft in plan["drafts"]:
            for part in draft["parts"]:
                if part["id"] == "areas":
                    part.update(kind="donut", variant="donut-legend")
        plan_file = folder / "검사용 계획.json"
        atomic(plan_file, json.dumps(plan, ensure_ascii=False))
    assert cmd("build", str(plan_file)) == 0
    for n in (1, 2, 3):
        path = folder / project.draft_name(n)
        source = read(path)
        findings, skipped = check.inspect(path)
        assert not findings
        if skipped:
            pytest.skip(skipped)
        if subject:
            assert "dm-series-3" in source
            source = source.replace('</head>', '<style>'
                                    '.dm-series-2 {stroke:#7f168d} .dm-series-3 {stroke:#be6400}'
                                    '.status-good {border-left:4px solid #008040}'
                                    '.status-warning {border-left:4px solid #bb5900}'
                                    '.status-error {border-left:4px solid #b00020}'
                                    '</style></head>')
            source = source.replace('</main>', '<div><p class="status-good">정상</p>'
                                    '<p class="status-warning">주의</p><p class="status-error">오류</p></div></main>')
            findings, skipped = check.inspect(path, source)
            assert not skipped
            assert not findings


def test_workflow_with_two_browser_edits_and_a_note(built, page):
    cmd, folder = built
    assert cmd("choose", "2") == 0
    path = folder / project.CHOSEN
    server = editor.EditorServer(("127.0.0.1", 0), editor.Handler)
    server.editor = editor.Editor(path)
    import secrets
    server.token = secrets.token_urlsafe(20)
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.host
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        page.set_viewport_size({"width": 1360, "height": 900})
        page.goto(server.origin + "/?token=" + server.token)
        alerts = page.locator('[data-part-id="alerts"]')
        alerts.click()
        page.get_by_role("button", name="간단한 목록", exact=True).click()
        from playwright.sync_api import expect
        expect(alerts).to_have_attribute("data-variant", "compact")
        field = page.get_by_label("제목", exact=True)
        field.fill("먼저 확인할 이상")
        field.press("Tab")
        expect(alerts.locator("h2")).to_have_text("먼저 확인할 이상")
        page.get_by_label("요청 내용").fill("제목 끝에 오늘이라고 적어 주세요.")
        page.get_by_role("button", name="이 부품에 메모 남기기").click()
        expect(page.locator(".pin")).to_have_text("1")
        assert cmd("confirm") == 1
        assert notes.main(["list", str(path), "--json"]) in (None, 0)
        assert notes.main(["begin", str(path), "n1"]) == 0
        changed, _ = edit(read(path), "set_field", "alerts", field="title", value="먼저 확인할 이상 · 오늘")
        atomic(path, changed)
        assert notes.main(["check", str(path), "n1"]) == 0
        assert notes.main(["done", "n1", "--at", str(path)]) == 0
        expect(page.locator(".pin")).to_have_count(0)
        expect(alerts.locator("h2")).to_have_text("먼저 확인할 이상 · 오늘")
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
    result = subprocess.run([sys.executable, str(ROOT / "scripts/check.py"), str(path), "--json"],
                            capture_output=True, text=True, encoding="utf8")
    assert result.returncode == 0, result.stdout or result.stderr
    assert json.loads(result.stdout) == {"findings": [], "rendered_skipped": None}
    final = subprocess.run([sys.executable, str(ROOT / "scripts/project.py"), "confirm"],
                           cwd=folder.parent.parent, capture_output=True, text=True, encoding="utf8")
    assert final.returncode == 0, final.stdout or final.stderr
    assert spec.verify(folder / "설계서.json", path)
    assert "에디터에서 바꿈 · 제목 끝에 오늘이라고 적어 주세요." in read(folder / "설계서.md")
    assert project.state(folder)["stage"] == "confirmed"


def test_verify_after_editor_operations_and_user_choice(built, monkeypatch):
    cmd, folder = built
    assert cmd("choose", "2") == 0
    path = folder / project.CHOSEN
    source = read(path)
    baseline = spec.collect(path, source)
    assert baseline["parts"][0]["reason"] == "어느 장비 현황인지와 자료의 기준을 같이 읽어요."
    source, _ = edit(source, "swap", "uptime", variant="spark", override=True)
    assert Document(source).parts["uptime"].attrs["data-user-choice"] == "true"
    [warning] = [w for w in check.static(source) if w["rule"] == "warning"]
    assert "직접 고른 부품" in warning["message"]
    assert warning["level"] == "확인해 보세요"
    swapped, _ = edit(source, "swap", "uptime", variant="basic")
    assert "data-user-choice" not in Document(swapped).parts["uptime"].attrs
    source, _ = edit(source, "move", "history", other="areas", where="before")
    source, _ = edit(source, "set_style", "history", property="grid-column", value="span 4")
    source, _ = edit(source, "remove", "running")
    source, addition = edit(source, "add", "stopped", kind="kpi", variant="inline")
    source, _ = edit(source, "set_field", "alerts", field="title", value="새 알림 제목")
    atomic(path, source)
    monkeypatch.setattr(check, "render_checks", lambda source: ([], ""))
    assert cmd("confirm") == 0
    output = folder / "설계서.json"
    saved = json.loads(read(output))
    assert spec.verify(output, path)
    assert "<!doctype" not in read(output)
    assert saved["grid"]["mobile"]["at"] == 390
    assert {"purpose", "viewer", "screen", "tokens", "grid", "parts"} <= saved.keys()
    by_id = {part["id"]: part for part in saved["parts"]}
    assert by_id["uptime"]["override"]
    assert by_id["alerts"]["fields"]["title"] == "새 알림 제목"
    assert "제목 ‘새 알림 제목’" in read(folder / "설계서.md")
    assert by_id[addition["selected"]]["data"]["fake"]
    assert by_id["history"]["size"]["columns"] == 4
    assert {"로딩", "빈 화면", "오류", "값이 없을 때"} == by_id["areas"]["states"].keys()
    assert by_id["areas"]["terms"]["en"] == "Data table"
    saved["parts"][0]["slot"] = "다른 자리"
    atomic(output, json.dumps(saved, ensure_ascii=False))
    assert not spec.verify(output, path)


def test_force_lists_open_notes(built, monkeypatch, capsys):
    cmd, folder = built
    assert cmd("choose", "1") == 0
    selected = folder / project.CHOSEN
    editor.save_note(editor.state_dir(selected), {"part_id": "areas", "name": "구역별 가동 장비",
                                                  "slot": "맨 아래", "request": "숫자 기준 적기"})
    monkeypatch.setattr(check, "render_checks", lambda source: ([], ""))
    assert cmd("confirm") == 1
    assert not (folder / "설계서.json").exists()
    assert cmd("confirm", "--force") == 0
    assert "n1" in capsys.readouterr().out
    assert "숫자 기준 적기" in read(folder / "설계서.md")


def test_skill_and_documented_commands():
    skill = read(ROOT / "SKILL.md")
    assert len(skill.splitlines()) < 500
    assert skill.startswith("---\nname: dashboard-maker\ndescription:")
    for trigger in ("대시보드 만들어줘", "대시보드 시안", "에디터 켜줘", "에디터 모드", "부품 바꿔줘",
                    "메모 적용해줘", "이 그래프 이름이 뭐야", "설계서 뽑아줘"):
        assert trigger in skill.split("---")[1]
    paths = ["SKILL.md", "references/any-screen.md"]
    commands = set()
    for path in paths:
        for name, action in re.findall(r'python "\$명령/([\w]+\.py)"(?: ([a-z]+))?', read(ROOT / path)):
            subcommand = [action] if name in {"project.py", "notes.py", "terms.py"} or name == "spec.py" and action == "verify" else []
            commands.add((name, *subcommand))
    for name, *action in sorted(commands):
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / name), *action, "--help"],
                                capture_output=True, text=True, encoding="utf8")
        assert result.returncode == 0, result.stderr

