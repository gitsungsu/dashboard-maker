
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

import editor
import notes
import parts
from htmldoc import Document, ScopeError, atomic, digest, edit, guard, read

SAMPLE = parts.ASSETS.parent / "sample" / "draft.html"


@pytest.fixture
def draft(tmp_path):
    path = tmp_path / "한글 경로" / "장비 시안.html"
    atomic(path, read(SAMPLE).replace("\n", "\r\n"))
    return path


def test_source_offsets_and_nested():
    source = ('<!doctype html>\r\n<!-- <article> -->\r\n<style>p{content:"</article>"}</style>'
              '<article data-part-id="a" data-name="바깥"><img alt="x > y">'
              '<section data-part-id="b" data-name="안쪽"><script>"</section>"</script>'
              '<svg><path d="M 2 3"/></svg><span data-field="title">값</span></section>'
              '<p>바깥 글</p></article><section data-part-id="c">끝</section>')
    doc = Document(source)
    child = doc.parts["b"]
    assert doc.fragment(child).endswith("</section>")
    after, result = edit(source, "set_field", "b", field="title", value="<script>확인()</script>")
    assert "\r\n" in after
    assert "&lt;script&gt;확인()&lt;/script&gt;" in after
    assert result["count"] == 2
    with pytest.raises(ScopeError, match="바깥"):
        guard(source, after.replace("바깥 글", "엉뚱한 글"), {"b"})


@pytest.mark.parametrize(("op", "args"), [
    ("swap", {"variant": "spark"}),
    ("set_field", {"field": "title", "value": "가동 장비"}),
    ("set_style", {"property": "grid-row", "value": "span 2"}),
    ("move", {"other": "p3", "where": "before"}),
    ("move", {"other": "p3", "where": "after"}),
    ("move", {"other": "p3", "where": "swap"}),
    ("remove", {}),
    ("add", {"kind": "table", "variant": "plain"}),
    ("duplicate", {}),
])
def test_every_operation_rejects_other_part(draft, op, args):
    before = read(draft)
    after, detail = edit(before, op, "p2", **args)
    assert "\r\n" in after and "\n" not in after.replace("\r\n", "")
    targets = {detail["selected"]} if op in {"add", "duplicate"} else {"p2"}
    if op == "move" and args["where"] == "swap":
        targets.add("p3")
    assert guard(before, after, targets, relocating=op == "move") == detail["count"]
    wrong = after.replace("구역별 가동 장비", "엉뚱한 수정")
    with pytest.raises(ScopeError, match="표 · 구역별 장비"):
        guard(before, wrong, targets, relocating=op == "move")


def test_guard_checks_boundaries_and_order():
    source = ' <p data-part-id="a">선택</p>  <p data-part-id="b">다른 곳</p>'
    moved_space = source[1:].replace("</p>  ", "</p>   ", 1)
    with pytest.raises(ScopeError):
        guard(source, moved_space, {"a"})
    base = read(SAMPLE)
    after, _ = edit(base, "move", "p2", other="p3", where="swap")
    with pytest.raises(ScopeError):
        guard(base, after, set())


def test_swap_keeps_fields_and_data(draft):
    source = read(draft)
    first = Document(source).parts["p2"]
    source, _ = edit(source, "set_style", "p2", property="min-height", value="128px")
    middle, _ = edit(source, "swap", "p2", variant="spark")
    doc = Document(middle)
    node = doc.parts["p2"]
    assert "delta" not in doc.own_fields(node)
    assert json.loads(node.attrs["data-kept"])["delta"] == "직전보다 +2%"
    assert node.attrs["style"] == "min-height: 128px"
    assert node.attrs["data-values"] == first.attrs["data-values"]
    assert node.name == first.name and node.attrs["data-slot"] == first.attrs["data-slot"]
    assert "<polyline" in doc.fragment(node)
    again, _ = edit(middle, "swap", "p2", variant="inline")
    assert "직전보다 +2%" in Document(again).fragment(Document(again).parts["p2"])
    assert {"header", "kpi", "trend", "table", "alert-list"} <= parts.catalog().keys()
    with pytest.raises(ValueError):
        edit(again, "set_style", "p2", property="color", value="url(https://x)")


def test_history_restart_stale_write_and_external(draft):
    original = draft.read_bytes()
    first = editor.Editor(draft)
    result = first.api("set_field", {"id": "p2", "version": digest(first.source),
                                    "args": {"field": "title", "value": "가동 중인 장비"}})
    assert result["count"] == len(Document(original.decode("utf-8")).parts) - 1
    assert b"\r\n" in draft.read_bytes()
    second = editor.Editor(draft)
    assert second.api("state", {})["undo"]
    second.api("undo", {"version": digest(second.source)})
    assert draft.read_bytes() == original
    third = editor.Editor(draft)
    third.api("redo", {"version": digest(third.source)})
    prior = digest(third.source)
    atomic(draft, read(draft).replace("가동 중인 장비", "바깥에서 편집"))
    with pytest.raises(editor.ExternalChange):
        third.api("remove", {"id": "p2", "version": prior})
    assert "바깥에서 편집" in read(draft)
    assert not third.api("state", {})["undo"]


@pytest.fixture
def server(draft):
    instance = editor.EditorServer(("127.0.0.1", 0), editor.Handler)
    instance.host = f"127.0.0.1:{instance.server_port}"
    instance.origin = "http://" + instance.host
    instance.token = "test-token"
    instance.editor = editor.Editor(draft)
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()
    thread.join()


def test_api_token_origin_host_and_traversal(server, draft):
    def call(path, headers=None, post=True):
        req = urllib.request.Request(server.origin + path, data=b"{}" if post else None,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with editor.LOOPBACK_OPENER.open(req) as reply:
                return reply.status, reply.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()
    assert call("/api/state")[0] == 403
    valid = {"X-DM-Token": server.token}
    assert call("/api/state", valid)[0] == 200
    assert call("/api/state", {**valid, "Origin": "https://other.test"})[0] == 403
    assert call("/api/state", {**valid, "Host": "other.test"})[0] == 403
    assert call("/%2e%2e/%2e%2e/secret", valid, False)[0] == 400
    assert call("/ui/overlay.js", post=False)[0] == 200
    assert call("/", post=False)[0] == 404
    assert b"dm-editor-config" in call("/?token=test-token", post=False)[1]
    assert b"dm-editor-config" not in draft.read_bytes()


def test_three_notes_guard_and_done(draft):
    instance = editor.Editor(draft)
    for key in ("p2", "p3", "p4"):
        instance.api("note", {"id": key, "request": key, "version": digest(instance.source)})
    ids = ["n1", "n2", "n3"]
    assert notes.draft_check("begin", draft, ids) == 0
    before = read(draft)
    atomic(draft, before.replace("구역별 가동 장비", "엉뚱한 수정"))
    assert notes.draft_check("check", draft, ids) == 1
    assert read(draft) == before
    for key in ("p2", "p3", "p4"):
        after, _ = edit(read(draft), "set_field", key, field="title", value=f"수정 {key}")
        atomic(draft, after)
    assert notes.draft_check("check", draft, ids) == 0
    assert notes.main(["done", *ids, "--at", str(draft)]) == 0
    assert all(item["status"] == "done" for item in editor.notes_at(editor.state_dir(draft)))


def test_foreign_source_bounds(tmp_path):
    source = tmp_path / "코드"
    page = source / "보기.html"
    other = source / "원본.js"
    atomic(page, "<main>\r\n<p>이전</p>\r\n</main>\r\n")
    atomic(other, "const raw = 1;\n")
    assert notes.file_begin(source, ["보기.html:2-2"]) == 0
    atomic(page, read(page).replace("이전", "이후"))
    assert notes.file_check(source) == 0
    atomic(other, "const raw = 2;\n")
    assert notes.file_check(source) == 1
    assert "이전" in read(page)
    assert read(other) == "const raw = 1;\n"


@pytest.mark.parametrize("dead_proxy", [False, True])
def test_daemon_reuses_server_and_stops(draft, monkeypatch, dead_proxy):
    if dead_proxy:
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.delenv("NO_PROXY", raising=False)
    def cli(action, *options):
        result = subprocess.run([sys.executable, editor.__file__, action, str(draft), *options],
                                capture_output=True, encoding="utf-8", timeout=12, check=True)
        return result.stdout.strip()

    url = cli("open", "--daemon", "--no-browser")
    try:
        assert url.startswith("http://127.0.0.1:")
        assert cli("status") == url
        assert cli("open", "--no-browser") == url
        with editor.LOOPBACK_OPENER.open(url, timeout=4) as reply:
            assert reply.status == 200
    finally:
        assert cli("stop") == "편집기를 닫았어요."
    assert cli("status") == "열려 있는 편집기가 없어요."


def test_locate_scoring_and_ambiguity(tmp_path, capsys):
    file = tmp_path / "다른 화면.html"
    atomic(file, "<section>\n<h2 data-testid='alarms'>최근 알람</h2>\n</section>\n")
    note = {"text": "최근 알람", "testid": "alarms", "location": str(file)}
    assert notes.locate(note, tmp_path) == 0
    assert "다른 화면.html:2" in capsys.readouterr().out
    atomic(file, read(file) + read(file))
    assert notes.locate(note, tmp_path) == 2
    assert "하나로 좁힐 수 없음" in capsys.readouterr().out


@pytest.fixture
def nested(draft):
    source = read(draft)
    outer = Document(source).parts["p2"]
    children = ('<div><section data-part-id="inner" data-name="안쪽">'
                '<span data-part-id="deep" data-name="더 안쪽">자세히</span></section></div>')
    source = source[:outer.close] + children + source[outer.close:]
    atomic(draft, source)
    return source


def test_nested_remove_api(server, draft, nested):
    def remove(args):
        request = urllib.request.Request(server.origin + "/api/remove", method="POST",
            data=json.dumps({"id": "p2", "version": digest(nested), "args": args}).encode(),
            headers={"Content-Type": "application/json", "X-DM-Token": server.token})
        try:
            with editor.LOOPBACK_OPENER.open(request) as reply:
                return reply.status, json.load(reply)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    for args in ({}, {"include_children": 1}):
        status, payload = remove(args)
        assert status == 400
        assert payload["children"] == ["안쪽", "더 안쪽"]
        assert read(draft) == nested
    status, payload = remove({"include_children": True})
    assert status == 200 and payload["count"] == len(Document(nested).parts) - 3
    after = read(draft)
    targets = {"p2", "inner", "deep"}
    assert targets.isdisjoint(Document(after).parts)
    assert guard(nested, after, targets) == len(Document(nested).parts) - len(targets)
    with pytest.raises(ScopeError, match="점검 일정"):
        guard(nested, after.replace("장비별 남은 점검 일수", "다른 내용"), targets)


def test_nested_duplicate_move_and_swap(nested, monkeypatch):
    before = Document(nested)
    copy, result = edit(nested, "duplicate", "p2")
    cloned = Document(copy)
    new_ids = cloned.parts.keys() - before.parts.keys()
    assert len(new_ids) == 3
    assert new_ids == {result["selected"], *(node.id for node in cloned.parts.values()
        if cloned.parts[result["selected"]].body <= node.start < node.end <= cloned.parts[result["selected"]].close)}
    assert [cloned.parts[key].name for key in cloned.parts if key in new_ids] == [
        before.parts[key].name for key in ("p2", "inner", "deep")]
    assert guard(nested, copy, new_ids) == len(before.parts)

    for where in ("after", "swap"):
        moved, result = edit(nested, "move", "p2", other="p3", where=where)
        doc = Document(moved)
        assert doc.parts["p3"].start < doc.parts["p2"].start
        assert doc.fragment(doc.parts["p2"]) == before.fragment(before.parts["p2"])
        assert result["count"] == len(before.parts) - (1 if where == "after" else 2)
    swapped, _ = edit(nested, "swap", "p2", variant="spark")
    doc = Document(swapped)
    assert doc.parts["p2"].body <= doc.parts["inner"].start < doc.parts["inner"].end <= doc.parts["p2"].close
    assert doc.fragment(doc.parts["inner"]) == before.fragment(before.parts["inner"])
    assert doc.parts["p2"].attrs["data-variant"] == "spark"
    monkeypatch.setattr(parts, "swap", lambda *args: '<img data-part-id="p2">')
    with pytest.raises(ValueError, match="안에 든 부품"):
        edit(nested, "swap", "p2", variant="spark")


def test_startup_lease_and_daemon_error(draft):
    command = [sys.executable, str(editor.UI.parent / "editor.py"), "open", str(draft), "--no-browser"]
    lease = editor.state_dir(draft) / "starting.lock"
    # Stop exactly when the URL is emitted, including before the next instruction.
    code = r"""
import builtins, os, sys
sys.path.insert(0, sys.argv.pop(1))
import editor
def crash_after_url(*args, **kwargs):
    builtins.print(*args, **kwargs)
    os._exit(9)
editor.print = crash_after_url
editor.main(sys.argv[1:])
"""
    result = subprocess.run([sys.executable, "-c", code, str(editor.UI.parent), *command[2:]],
                            capture_output=True, encoding="utf-8", timeout=8)
    assert result.stdout.startswith("http://127.0.0.1:") and result.returncode == 9
    assert not lease.exists()

    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait(timeout=5)
    editor.save_json(lease, {"pid": dead.pid})
    try:
        result = subprocess.run([*command, "--daemon"], capture_output=True, encoding="utf-8", timeout=8)
        assert result.returncode == 0, result.stderr
        assert result.stdout.startswith("http://127.0.0.1:")
    finally:
        subprocess.run([*command[:2], "stop", str(draft)], capture_output=True, timeout=8)
    bad_draft = draft.with_stem("닫히지 않은 시안")
    atomic(bad_draft, '<section data-part-id="unclosed">')
    result = subprocess.run([*command[:3], str(bad_draft), "--no-browser", "--daemon"], capture_output=True, encoding="utf-8", timeout=8)
    assert result.returncode == 1
    assert "닫는 태그가 없는 부품" in result.stderr
    assert not (editor.state_dir(bad_draft) / "starting.lock").exists()


def test_drafts_use_distinct_daemon_ports(draft):
    other = draft.with_stem("다른 시안")
    atomic(other, read(draft))
    def cli(action, path, *options):
        result = subprocess.run([sys.executable, editor.__file__, action, str(path), *options],
                                capture_output=True, encoding="utf-8", timeout=12, check=True)
        return result.stdout.strip()

    options = ("--daemon", "--no-browser")
    try:
        first = cli("open", draft, *options)
        second = cli("open", other, *options)
        assert urllib.parse.urlsplit(first).port != urllib.parse.urlsplit(second).port
        assert cli("status", draft) == first
        assert cli("status", other) == second
    finally:
        for path in (draft, other):
            cli("stop", path)


@pytest.mark.parametrize("endings", [("\n", "\n", "\n"), ("\r\n", "\r\n", "\r\n"),
                                     ("\n", "\r\n", "\n")])
def test_notes_draft_repairs_editor_format_and_saves_rejection(tmp_path, capsys, endings):
    draft = tmp_path / "시안.html"
    a, b, c = endings
    original = (f'<main>{a}<p data-part-id="target" data-slot="위">이전</p>{b}'
                f'<p data-part-id="other">나머지</p>{c}</main>')
    atomic(draft, original)
    instance = editor.Editor(draft)
    instance.api("note", {"id": "target", "request": "제목", "version": digest(original)})
    assert notes.draft_check("begin", draft, ["n1"]) == 0

    expected = original.replace("이전", "이후")
    edited = "\ufeff" + expected.replace("\r\n", "\n")
    if a == "\n":
        edited = edited.replace("\n", "\r\n")
    with pytest.raises(ScopeError):
        guard(original, edited, ["target"])
    atomic(draft, edited)
    assert notes.draft_check("check", draft, ["n1"]) == 0
    assert read(draft) == expected

    for invalid in (edited.replace("나머지", "나머지 "), edited.replace("<main>", "<main >")):
        atomic(draft, invalid)
        assert notes.draft_check("check", draft, ["n1"]) == 1
        assert read(draft) == original
        backups = list(editor.state_dir(draft).glob("rejected-*"))
        [backup] = [p for p in backups if p.read_bytes() == invalid.encode("utf-8")]
        assert str(backup) in capsys.readouterr().out


@pytest.mark.parametrize("original,saved,expected", [
    ("첫 줄\n이전\n마지막\n", "\ufeff첫 줄\r\n이후\r\n마지막\r\n", "첫 줄\n이후\n마지막\n"),
    ("\ufeff첫 줄\r\n이전\r\n마지막\r\n", "첫 줄\n이후\n마지막\n", "\ufeff첫 줄\r\n이후\r\n마지막\r\n"),
    ("첫 줄\r\n이전\r\n마지막\n", "첫 줄\n이후\n마지막\n", "첫 줄\r\n이후\r\n마지막\n"),
])
def test_notes_files_repair_format_and_save_rejection(tmp_path, capsys, original, saved, expected):
    path = tmp_path / "코드.ts"
    atomic(path, original)
    assert notes.file_begin(tmp_path, ["코드.ts:2-2"]) == 0
    atomic(path, saved)
    assert notes.file_check(tmp_path) == 0
    assert read(path) == expected

    invalid = saved.replace("마지막", "마지막 ")
    atomic(path, invalid)
    added = tmp_path / "새 파일.js"
    atomic(added, "새 작업")
    assert notes.file_check(tmp_path) == 1
    assert read(path) == original
    assert not added.exists()
    [backup] = (tmp_path / ".dashboard-maker").glob("rejected-*")
    assert read(backup / path.name) == invalid
    assert read(backup / added.name) == "새 작업"
    assert str(backup) in capsys.readouterr().out


def test_mixed_ending_change_outside_selection_is_rejected(tmp_path):
    path = tmp_path / "코드.ts"
    original = "first\r\nsecond\r\nthird\nfourth\r\n"
    atomic(path, original)
    assert notes.file_begin(tmp_path, ["코드.ts:2-2"]) == 0
    atomic(path, original.replace("second", "edited").replace("first\r\n", "first\n"))
    assert notes.file_check(tmp_path) == 1
    assert read(path) == original


def test_skill_documents_closing_only_its_own_daemon():
    instructions = read(SAMPLE.parents[2] / "SKILL.md")
    section = instructions.split("## 4. 편집")[1].split("## 5.")[0]
    assert 'editor.py" stop "$시안"' in section
    assert "이 스킬이 시작한" in section
    assert "닫아 달라고" in section


def test_mixed_draft_alignment_keeps_endings_at_part_boundaries(tmp_path):
    path = tmp_path / "draft.html"
    before = ('<main>\n<p data-part-id="a" data-slot="위">이전</p>\r\n'
              '<p data-part-id="b">나머지</p>\n</main>\r\n')
    atomic(path, before)
    instance = editor.Editor(path)
    instance.api("note", {"id": "a", "request": "두 줄", "version": digest(before)})
    assert notes.draft_check("begin", path, ["n1"]) == 0
    edited = before.replace("이전", "새 줄\n둘째 줄").replace("\r\n", "\n")
    atomic(path, edited)
    assert notes.draft_check("check", path, ["n1"]) == 0
    assert read(path) == before.replace("이전", "새 줄\n둘째 줄")
    atomic(path, edited.replace('data-part-id="b"', 'data-part-id="b" '))
    assert notes.draft_check("check", path, ["n1"]) == 1
    assert read(path) == before
