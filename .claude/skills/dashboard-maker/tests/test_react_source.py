import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

import editor
import notes
import screen
from htmldoc import atomic

playwright = pytest.importorskip("playwright.sync_api")


def vite_command(*args):
    return ["node", "node_modules/vite/bin/vite.js", *args]


def stop_vite(proc):
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


@pytest.fixture(params=["dev", "production"])
def real_react(request):
    configured = os.environ.get("DM_REACT_APP")
    if not configured:
        pytest.skip("Set DM_REACT_APP to the installed React 19/Vite fixture folder.")
    original = Path(configured).resolve(strict=True)
    assert (original / "node_modules/vite/bin/vite.js").is_file(), "DM_REACT_APP needs installed Vite"
    with tempfile.TemporaryDirectory(prefix="dm-react-") as temp:
        work = Path(temp)
        app = work / "app"
        shutil.copytree(original, app, ignore=lambda folder, names: (
            {"dist", ".dashboard-maker"} if Path(folder) == original else
            {".vite", ".vite-temp"} if Path(folder) == original / "node_modules" else set()
        ))
        env = {**os.environ, "npm_config_offline": "true"}
        production = request.param == "production"
        if production:
            result = subprocess.run(vite_command("build"), cwd=app, env=env, capture_output=True, timeout=60)
            assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        command = vite_command(*(["preview"] if production else []),
                               "--host", "127.0.0.1", "--port", str(port), "--strictPort")
        with (work / "vite.log").open("wb") as log:
            proc = subprocess.Popen(command, cwd=app, env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline = time.monotonic() + 25
                while proc.poll() is None and time.monotonic() < deadline:
                    try:
                        with opener.open(url, timeout=1):
                            break
                    except OSError:
                        time.sleep(.15)
                else:
                    pytest.fail((work / "vite.log").read_text(encoding="utf-8", errors="replace"))
                yield url, app, work / "notes", production
            finally:
                stop_vite(proc)


def add_note(page, element, request, count):
    element.click()
    page.get_by_label("요청 내용").fill(request)
    page.get_by_role("button", name="이 부품에 메모 남기기").click()
    playwright.expect(page.locator(".pin")).to_have_count(count)


def notes_cli(*args):
    return subprocess.run([sys.executable, str(Path(notes.__file__)), *map(str, args)],
                          capture_output=True, encoding="utf-8", timeout=15)


def test_real_react_note_locations(real_react):
    url, app, out, production = real_react
    sources = {file: file.read_bytes() for file in (app / "src").glob("*.jsx")}
    page = screen.launch(url, source=app, out=out, headless=True)
    page.set_default_timeout(8000)
    try:
        add_note(page, page.locator("section.alarms h2"), "알람 표 제목을 바꿔 주세요.", 1)
        if not production:
            add_note(page, page.locator("section.kpi", has_text="수율").locator("h3"),
                     "수율 카드 제목을 바꿔 주세요.", 2)
    finally:
        page.context.close()
        page._dashboard_playwright.stop()
    alarm, *cards = editor.notes_at(out / ".dashboard-maker")
    located = notes_cli("locate", alarm["id"], "--source", app, "--at", out)
    assert located.returncode == 0, located.stderr
    alarm_output = located.stdout
    if production:
        assert alarm["react"]["debug"] == "unavailable"
        assert alarm["react"]["definition"] is None
        assert "React 디버그 위치 정보가 없어요" in alarm_output
        assert "AlarmTable.jsx:7" in alarm_output
    else:
        assert alarm["react"]["chain"] == ["AlarmTable", "App"]
        assert alarm["react"]["definition"]["file"] == "src/AlarmTable.jsx"
        assert alarm["react"]["definition"]["approximate"] is False
        assert "AlarmTable.jsx:6" in alarm_output
        assert alarm["react"]["call_site"]["line"] == 12
        [card] = cards
        assert card["react"]["chain"] == ["KpiCard", "App"]
        assert card["react"]["definition"] == {"file": "src/KpiCard.jsx", "line": 3,
                                               "column": 5, "approximate": False}
        assert card["react"]["call_site"]["line"] == 9
        located = notes_cli("locate", card["id"], "--source", app, "--at", out)
        assert located.returncode == 0, located.stderr
        card_output = located.stdout
        assert "KpiCard.jsx:3" in card_output and "App.jsx:9" in card_output
        assert "3곳" in card_output and "정의를 고치면 모두 바뀌어요" in card_output
    listed = notes_cli("list", out)
    assert listed.returncode == 0, listed.stderr
    listing = listed.stdout
    assert all("  " + line in listing for line in alarm_output.splitlines())
    if not production:
        assert all("  " + line in listing for line in card_output.splitlines())
    assert all(file.read_bytes() == data for file, data in sources.items())


def test_shared_component_ambiguous_or_resolved_by_instance_text(tmp_path, capsys):
    atomic(tmp_path / "Card.jsx", 'export function Card() { return <section /> }\n')
    atomic(tmp_path / "App.jsx", 'import { Card } from "./Card"\n'
           '<Card label="가동률" />\n<Card label="수율" />\n<Card label="알람" />\n')
    note = {"react": {"chain": ["Card", "App"], "debug": "available",
                      "call_site": {"file": "App.jsx", "line": 50, "approximate": True}}}
    assert notes.locate({**note, "text": "수율"}, tmp_path) == 0
    out = capsys.readouterr().out
    assert "Card.jsx:1" in out and "App.jsx:3" in out and "3곳" in out
    assert notes.locate({**note, "text": "같은 카드"}, tmp_path) == 2
    out = capsys.readouterr().out
    assert "Card.jsx:1" in out and "3곳" in out and "하나로 좁힐 수 없음" in out



# Captured from the fixture at the KPI section and its parent KpiCard fiber.
VITE_ORIGIN = "http://127.0.0.1:51178"
REACT_19_STACK = """Error: react-stack-top-frame
    at exports.jsxDEV (http://127.0.0.1:51178/node_modules/.vite/deps/react_jsx-dev-runtime.js?v=28009e05:196:25)
    at %s
    at Object.react_stack_bottom_frame (http://127.0.0.1:51178/node_modules/.vite/deps/react-dom_client.js?v=2ff92059:14132:12)
    at renderWithHooks (http://127.0.0.1:51178/node_modules/.vite/deps/react-dom_client.js?v=2ff92059:4397:19)"""


@pytest.mark.parametrize("version", ["19", "18", "production"])
def test_react_fiber_unit(version):
    collector = (editor.UI / "react_source.js").read_text(encoding="utf-8")
    markup = REACT_19_STACK % f"KpiCard ({VITE_ORIGIN}/src/KpiCard.jsx:4:25)"
    use = REACT_19_STACK % f"App ({VITE_ORIGIN}/src/App.jsx:34:22)"
    # Framework and foreign frames precede the app frame, including outside node_modules.
    markup = markup.replace("    at KpiCard", "\n".join([
        f"    at vite ({VITE_ORIGIN}/@vite/client:12:4)",
        f"    at vite ({VITE_ORIGIN}/.vite/client.js:12:4)",
        f"    at react ({VITE_ORIGIN}/react-dom.js:12:4)",
        f"    at jsx ({VITE_ORIGIN}/react_jsx-runtime.js:12:4)",
        f"    at next ({VITE_ORIGIN}/_next/static/main.js:12:4)",
        "    at webpack (webpack-internal:///src/runtime.js:12:4)",
        "    at other (https://unrelated.invalid/remote.js:12:4)",
        "    at KpiCard",
    ]))
    with playwright.sync_playwright() as runner:
        browser = runner.chromium.launch()
        page = browser.new_page()
        requests = []

        def module(route):
            requests.append(route.request.url)
            route.fulfill(body="no inline map", content_type="text/javascript")

        page.route(VITE_ORIGIN + "/nested/page", lambda route: route.fulfill(
            body="<section></section>", content_type="text/html"))
        page.route(VITE_ORIGIN + "/src/**", module)
        page.goto(VITE_ORIGIN + "/nested/page")
        values = json.dumps([version, markup, use.replace("/src/App.jsx", "/src/%EC%95%B1.jsx?v=1#hash")])
        actual = page.evaluate(r"""async () => {
            """ + collector + """
            const [version, markup, use] = """ + values + """;
            const node = document.querySelector("section");
            const card = {type: function KpiCard(){}, return: {type: function App(){}}};
            const host = {type: "section", return: card};
            node.__reactFiber$test = host;
            if (version === "19") {
                host._debugStack = {stack: markup};
                card._debugStack = {stack: use};
            } else if (version === "18") {
                host._debugSource = {fileName: "src/KpiCard.jsx", lineNumber: 3, columnNumber: 5};
                card._debugSource = {fileName: "src/App.jsx", lineNumber: 9, columnNumber: 9};
            }
            return dmReactSource.resolve(dmReactSource.collect(node));
        }""")
        browser.close()
    assert actual["chain"] == ["KpiCard", "App"]
    if version == "19":
        assert actual["debug"] == "available"
        assert actual["definition"] == {"file": "src/KpiCard.jsx", "line": 4, "column": 25,
                                        "approximate": True}
        assert actual["call_site"] == {"file": "src/앱.jsx", "line": 34, "column": 22,
                                       "approximate": True}
        assert set(requests) == {VITE_ORIGIN + "/src/KpiCard.jsx", VITE_ORIGIN + "/src/%EC%95%B1.jsx?v=1"}
    elif version == "18":
        assert actual["debug"] == "available"
        assert actual["definition"] == {"file": "src/KpiCard.jsx", "line": 3, "column": 5,
                                        "approximate": False}
        assert actual["call_site"] == {"file": "src/App.jsx", "line": 9, "column": 9,
                                       "approximate": False}
        assert requests == []
    else:
        assert actual["debug"] == "unavailable"
        assert actual["definition"] is actual["call_site"] is None
        assert requests == []
