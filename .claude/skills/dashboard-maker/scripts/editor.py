
import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import parts
import terms
from htmldoc import Document, IncludeChildren, atomic, digest, edit, read

UI = Path(__file__).resolve().parent / "editor_ui"
LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def state_dir(draft):
    return safe_path(draft.parent, str(Path(".dashboard-maker") / draft.stem))


def load_json(path, default):
    if path.is_symlink() or path.is_junction():
        raise ValueError("바로 가기에는 편집 기록을 둘 수 없어요.")
    try:
        return json.loads(read(path))
    except FileNotFoundError:
        return default


def save_json(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def notes_at(folder):
    return load_json(folder / "notes.json", [])


@contextmanager
def file_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path = safe_path(path.parent, path.name)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def note_lock(folder):
    return file_lock(folder / "notes.lock")


def save_note(folder, info):
    with note_lock(folder):
        notes = notes_at(folder)
        index = max((int(note["id"][1:]) for note in notes), default=0) + 1
        note = {"id": f"n{index}", "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "status": "open", **info}
        save_json(folder / "notes.json", notes + [note])
    return note


class ExternalChange(ValueError):
    pass


class Editor:
    def __init__(self, draft):
        self.draft = draft
        self.folder = state_dir(draft)
        self.journal = self.folder / "undo.json"
        self.lock = threading.RLock()
        source = read(draft)
        Document(source)
        self.state = load_json(self.journal, {"snapshots": [source], "index": 0, "external": 0})
        pending = self.state.get("pending")
        if pending and source == pending["snapshots"][pending["index"]]:
            self.state = pending
        else:
            self.state.pop("pending", None)
        self.refresh(source)
        save_json(self.journal, self.state)

    @property
    def source(self):
        return self.state["snapshots"][self.state["index"]]

    def refresh(self, source=None):
        source = read(self.draft) if source is None else source
        if digest(source) == digest(self.source):
            return False
        self.state = {"snapshots": [source], "index": 0, "external": self.state["external"] + 1}
        save_json(self.journal, self.state)
        return True

    def commit(self, next_state, action, detail):
        save_json(self.journal, {**self.state, "pending": next_state})
        def unchanged():
            if self.refresh():
                raise ExternalChange("파일이 편집기 밖에서 바뀌었어요. 새 내용을 불러왔어요.")

        source = next_state["snapshots"][next_state["index"]]
        atomic(self.draft, source, verify=unchanged)
        self.state = next_state
        save_json(self.journal, self.state)
        log = self.folder / "history.jsonl"
        with log.open("a", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps({"time": time.time(), "action": action,
                                     "hash": digest(source), **detail}, ensure_ascii=False) + "\n")

    def api(self, action, data):
        if action in {"ping", "stop"}:
            return {}
        with self.lock:
            self.refresh()
            version = digest(self.source)
            state = {"version": version, "external": self.state["external"],
                     "undo": self.state["index"] > 0,
                     "redo": self.state["index"] < len(self.state["snapshots"]) - 1}
            if action == "state":
                return {**state, "notes": notes_at(self.folder)}
            doc = Document(self.source)
            if action == "catalog":
                return parts.catalog()
            if action == "variants":
                return parts.previews(parts.catalog()[data["kind"]])
            if action == "search":
                library = parts.catalog()
                results = []
                for term in terms.find(str(data["query"])[:120], parts_only=True):
                    for link in term["parts"]:
                        meta = library[link["kind"]]
                        variant = next(v for v in parts.previews(meta) if v["id"] == link["variant"])
                        results.append({**variant, "kind": link["kind"], "term": term["name"],
                                        "match": term.get("match", "")})
                return results
            if action == "cross-variants":
                node = doc.parts[data["id"]]
                kind = parts.catalog()[data["kind"]]
                return [{**v, "html": parts.swap(doc, node, v["id"], kind["kind"])}
                        for v in kind["variants"]]
            if action == "part":
                node = doc.parts[data["id"]]
                fields, values = parts.data(doc, node)
                library = parts.catalog()
                kind = library[node.attrs["data-part"]]
                choices = [
                    {"kind": target["kind"], "name": target["name"],
                     "reason": parts.incompatibility(kind, target, values)}
                    for target in library.values()
                    if kind["kind"] != target["kind"] and kind["shape"] == target["shape"]
                ]
                actual = {key: fields[key] for key in doc.own_fields(node)}
                siblings = [p.id for p in doc.parts.values() if p.parent is node.parent]
                return {"name": node.name, "slot": node.attrs["data-slot"], "kind": kind["name"],
                        "variant": node.attrs["data-variant"], "fields": actual,
                        "kindID": kind["kind"], "word": terms.card_label(kind), "cross": choices,
                        "style": node.attrs.get("style", ""), "siblings": siblings,
                        "children": [part.name for part in doc.descendants(node)],
                        "variants": [{**v, "html": parts.swap(doc, node, v["id"])}
                                     for v in kind["variants"]]}
            if data.get("version") != version:
                raise ExternalChange("파일이 편집기 밖에서 바뀌었어요. 새 내용을 불러왔어요.")
            if action == "note":
                node = doc.parts[data["id"]]
                request = data["request"].strip()
                if not request:
                    raise ValueError("메모를 적어 주세요.")
                return save_note(self.folder, {"part_id": node.id, "name": node.name,
                                               "slot": str(data.get("slot", node.attrs["data-slot"]))[:100],
                                               "request": request})
            current = self.state["index"]
            snapshots = self.state["snapshots"]
            if action in {"undo", "redo"}:
                index = current + (-1 if action == "undo" else 1)
                if not 0 <= index < len(snapshots):
                    raise ValueError("되돌릴 작업이 없어요." if action == "undo" else "다시 할 작업이 없어요.")
                self.commit({**self.state, "index": index}, action, {})
                return {"version": digest(self.source)}
            source, result = edit(self.source, action, data["id"], **data.get("args", {}))
            if source != self.source:
                self.commit({**self.state, "index": current + 1,
                             "snapshots": snapshots[:current + 1] + [source]}, action, result)
            return {**result, "version": digest(self.source)}


def safe_path(base, relative):
    item = Path(relative)
    if item.is_absolute() or item.drive or ".." in item.parts:
        raise ValueError("이 파일을 열 수 없어요.")
    candidate = base
    for piece in item.parts:
        candidate = candidate / piece
        if candidate.is_symlink() or candidate.is_junction():
            raise ValueError("이 파일을 열 수 없어요.")
    if not candidate.resolve().is_relative_to(base.resolve()):
        raise ValueError("이 파일을 열 수 없어요.")
    return candidate


class EditorServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    server_version = "DashboardMaker"
    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def send_body(self, status, content, media):
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", media + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, content):
        self.send_body(status, json.dumps(content, ensure_ascii=False), "application/json")

    def route(self, post=False):
        server = self.server
        origin = self.headers.get("Origin")
        site = self.headers.get("Sec-Fetch-Site")
        if (self.headers.get_all("Host") != [server.host]
                or (origin is not None and origin != server.origin)
                or site == "cross-site"):
            self.json(403, {"error": "이 주소에서는 편집기를 열 수 없어요."})
            return
        url = urllib.parse.urlsplit(self.path)
        route = urllib.parse.unquote(url.path)
        try:
            safe_path(server.editor.draft.parent, route.lstrip("/"))
            if post:
                if not route.startswith("/api/") or not secrets.compare_digest(
                        self.headers.get("X-DM-Token", ""), server.token):
                    self.json(403, {"error": "편집기 주소를 다시 열어 주세요."})
                    return
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 256_000:
                    raise ValueError("보낼 내용이 너무 길거나 비어 있어요.")
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("보낸 내용을 읽을 수 없어요.")
                action = route.removeprefix("/api/")
                result = server.editor.api(action, json.loads(self.rfile.read(size)))
                self.json(200, result)
                if action == "stop":
                    threading.Thread(target=server.shutdown, daemon=True).start()
            elif route == "/" and urllib.parse.parse_qs(url.query).get("token") == [server.token]:
                with server.editor.lock:
                    server.editor.refresh()
                    source = server.editor.source
                injection = (
                    f'<script id="dm-editor-config" type="application/json">'
                    + json.dumps({"mode": "draft", "token": server.token, "version": digest(source),
                                  "css": read(UI / "overlay.css"),
                                  "partsCSS": read(parts.ASSETS / "parts.css")}).replace("<", "\\u003c")
                    + '</script><script src="/ui/overlay.js" defer></script>'
                )
                # Appending avoids matching closing-tag text in a script or comment.
                self.send_body(200, source + injection, "text/html")
            elif route == "/ui/overlay.js":
                self.send_body(200, read(safe_path(UI, "overlay.js")), "text/javascript")
            else:
                self.json(404, {"error": "이 파일을 찾을 수 없어요."})
        except IncludeChildren as error:
            self.json(400, {"error": str(error), "children": error.names})
        except ExternalChange as error:
            self.json(409, {"error": str(error)})
        except (KeyError, TypeError, ValueError, OSError) as error:
            message = str(error) if isinstance(error, ValueError) else "이 작업을 마치지 못했어요."
            self.json(400, {"error": message})

    def do_GET(self):
        self.route()

    def do_POST(self):
        self.route(post=True)


def control(info, action):
    address = f"http://127.0.0.1:{info['port']}/api/{action}"
    request = urllib.request.Request(address, data=b"{}", headers={
        "Content-Type": "application/json", "X-DM-Token": info["token"]})
    try:
        with LOOPBACK_OPENER.open(request, timeout=.6) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None


def existing(lock):
    info = load_json(lock, {})
    return info if info.get("port") and control(info, "ping") is not None else None


def serve(draft, start_port, browser):
    lock = state_dir(draft) / "lock.json"
    # The OS releases this lock even if the process is killed during startup.
    mutex = lock.with_name("startup.mutex")
    with file_lock(mutex):
        lock.with_name("starting.lock").unlink(missing_ok=True)
        info = existing(lock)
        if info:
            server = None
            url = info["url"]
        else:
            server, url = start_server(draft, start_port, lock)
    print(url, flush=True)
    if browser:
        threading.Timer(.05, webbrowser.open, args=(url,)).start()
    if server:
        try:
            server.serve_forever()
        finally:
            server.server_close()
            with file_lock(mutex):
                if load_json(lock, {}).get("url") == url:
                    lock.unlink(missing_ok=True)


def start_server(draft, start_port, lock):
    editor = Editor(draft)
    for port in range(start_port, min(start_port + 101, 65536)):
        try:
            server = EditorServer(("127.0.0.1", port), Handler)
            break
        except OSError as error:
            if error.errno not in (98, 10048, 10013, 48):
                raise
    else:
        raise ValueError("편집기를 열 자리가 없어요.")
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = f"http://{server.host}"
    server.token = secrets.token_urlsafe(32)
    server.editor = editor
    url = f"{server.origin}/?token={server.token}"
    try:
        save_json(lock, {"port": server.server_port, "token": server.token, "url": url})
    except BaseException:
        server.server_close()
        raise
    return server, url


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="시안 편집기")
    parser.add_argument("action", choices=["open", "status", "stop"])
    parser.add_argument("draft", type=Path)
    parser.add_argument("--port", type=int, default=6070)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--daemon", action="store_true")
    args = parser.parse_args(argv)
    draft = args.draft.absolute()
    if safe_path(draft.parent.resolve(), draft.name).resolve() != draft:
        raise ValueError("바로 가기가 아닌 시안 파일을 골라 주세요.")
    if not draft.is_file():
        raise ValueError("시안 파일을 찾을 수 없어요.")
    lock = state_dir(draft) / "lock.json"
    info = existing(lock)
    if args.action != "open":
        if info and args.action == "stop":
            control(info, "stop")
            print("편집기를 닫았어요.")
        else:
            print(info["url"] if info else "열려 있는 편집기가 없어요.")
    elif args.daemon and not info:
        command = [sys.executable, str(Path(__file__).resolve()), "open", str(draft),
                   "--port", str(args.port), "--no-browser"]
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, encoding="utf-8",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with child.stdout:
            url = child.stdout.readline().strip()
            if not url.startswith("http://127.0.0.1:"):
                reason = (url + "\n" + child.stdout.read()).strip()
                child.wait()
                raise ValueError(reason or f"편집기가 종료됐어요. 종료 코드 {child.returncode}")
        print(url)
        if not args.no_browser:
            webbrowser.open(url)
    else:
        serve(draft, args.port, not args.no_browser)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
