
import argparse
import json
import os
import re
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

import inventory
import layout
import parts
import questions
import tables
import terms
from htmldoc import Document, IncludeChildren, atomic, digest, edit, read

UI = Path(__file__).resolve().parent / "editor_ui"
LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def overlay_source():
    render_js = read(Path(__file__).resolve().with_name("render_checks.js")).strip()
    return ("(() => {\nconst __dmRenderChecks = " + render_js + ";\n"
            + read(UI / "icons.js") + "\n"
            + read(UI / "data_editor.js") + "\n"
            + read(UI / "source_table.js") + "\n"
            + read(UI / "studio.js") + "\n"
            + read(UI / "ideas.js") + "\n"
            + read(UI / "overlay.js") + "\n})();")


SAFE_EVIDENCE_OPS = frozenset({"max", "min", "latest", "delta", "count", "missing", "target_gap", "range"})
TABLE = re.compile(r'(<script id="dm-data" type="application/json">)(.*?)(?=</script>)', re.S)
UNSAFE_URI = re.compile(r"(?:https?|javascript|data|vbscript|file)\s*:", re.I)


EVIDENCE_REQUIRES = frozenset({"orderedTime", "sameUnit"})


def _clean_evidence(raw):
    if not isinstance(raw, dict):
        return None
    op = raw.get("op")
    if not isinstance(op, str) or op not in SAFE_EVIDENCE_OPS:
        return None
    allowed = {"op", "id", "label", "unit", "period", "rank", "value", "target"}
    cleaned = {"op": op}
    if "requires" in raw:
        needs = raw["requires"]
        if not isinstance(needs, list) or not all(isinstance(n, str) and n in EVIDENCE_REQUIRES for n in needs):
            return None
        cleaned["requires"] = needs
    for key in allowed - {"op"}:
        if key not in raw:
            continue
        val = raw[key]
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            cleaned[key] = val
        elif isinstance(val, str):
            text = val.strip()[:80]
            if UNSAFE_URI.search(text):
                return None
            cleaned[key] = text
        elif val is None:
            cleaned[key] = None
        else:
            return None
    return cleaned


def _read_evidence(raw):
    """Accept one record or a list, and name every record the editor cannot check."""
    records = raw if isinstance(raw, list) else [raw]
    kept, dropped = [], []
    for record in records[:4]:
        cleaned = _clean_evidence(record)
        if cleaned:
            kept.append(cleaned)
        else:
            op = record.get("op") if isinstance(record, dict) else None
            safe = isinstance(op, str) and re.fullmatch(r"[\w-]{1,24}", op)
            dropped.append(f"확인할 수 없는 근거 ‘{op}’" if safe else "형식을 읽을 수 없는 근거")
    if len(records) > 4:
        dropped.append(f"4개를 넘는 근거 {len(records) - 4}개")
    return (kept if isinstance(raw, list) else kept[0] if kept else None), dropped


def _clean_suggested_part(raw):
    if raw is None:
        return None
    catalog = parts.catalog()
    if isinstance(raw, str) and raw in catalog:
        return {"kind": raw, "variant": catalog[raw]["variants"][0]["id"]}
    if isinstance(raw, dict):
        kind = raw.get("kind")
        if isinstance(kind, str) and kind in catalog:
            meta = catalog[kind]
            variant = raw.get("variant")
            if not isinstance(variant, str) or not any(v["id"] == variant for v in meta["variants"]):
                variant = meta["variants"][0]["id"]
            return {"kind": kind, "variant": variant}
    return None


def read_ideas(path):
    if not path:
        return []
    try:
        items = load_json(path, [])
        if isinstance(items, list) and len(items) == 3:
            ideas = []
            for item in items:
                if not (isinstance(item.get("next", ""), str) and isinstance(item.get("type", ""), str)
                        and type(item.get("width", 1)) is int):
                    continue
                entry = {
                    "name": item["name"].strip()[:28],
                    "why": item["why"].strip()[:150],
                    "first": item["first"].strip()[:120],
                    "width": item.get("width"),
                    "type": item.get("type", "")[:30],
                    "next": item.get("next", "")[:120],
                }
                if isinstance(item.get("question"), str) and item["question"].strip():
                    q_text = item["question"].strip()[:120]
                    if not UNSAFE_URI.search(q_text):
                        entry["question"] = q_text
                if isinstance(item.get("limit"), str) and item["limit"].strip():
                    l_text = item["limit"].strip()[:200]
                    if not UNSAFE_URI.search(l_text):
                        entry["limit"] = l_text
                suggested = _clean_suggested_part(item.get("suggestedPart"))
                if suggested:
                    entry["suggestedPart"] = suggested
                if item.get("evidence"):
                    ev, dropped = _read_evidence(item["evidence"])
                    if ev:
                        entry["evidence"] = ev
                    if dropped:
                        entry["dropped"] = dropped
                ideas.append(entry)
            if len(ideas) == 3:
                return ideas
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    return []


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


def pack(state):
    """Store each embedded table once; most undo steps share the same one."""
    stored = {}

    def shrink(source):
        match = TABLE.search(source)
        if not match:
            return source
        key = digest(match[2])
        stored[key] = match[2]
        return {"table": key, "before": source[:match.start(2)], "after": source[match.end(2):]}

    def walk(item):
        packed = {**item, "snapshots": [shrink(s) for s in item["snapshots"]]}
        if item.get("pending"):
            packed["pending"] = walk(item["pending"])
        return packed

    packed = walk(state)
    return {**packed, "tables": stored} if stored else packed


def unpack(state):
    stored = state.pop("tables", {})
    for item in filter(None, (state, state.get("pending"))):
        item["snapshots"] = [s if isinstance(s, str) else s["before"] + stored[s["table"]] + s["after"]
                             for s in item["snapshots"]]
    return state


class ExternalChange(ValueError):
    pass


class Editor:
    def __init__(self, draft):
        self.draft = draft
        self.folder = state_dir(draft)
        self.journal = self.folder / "undo.json"
        self.lock = threading.RLock()
        source = read(draft)
        if 'id="dm-views"' in source:
            raise ValueError("필터가 움직이는 내보낸 파일이에요. 편집하려면 원래 시안(시안.html)을 열어 주세요.")
        Document(source)
        self.state = unpack(load_json(self.journal, {"snapshots": [source], "labels": ["처음 상태"],
                                                     "index": 0, "external": 0}))
        pending = self.state.get("pending")
        if pending and source == pending["snapshots"][pending["index"]]:
            self.state = pending
        else:
            self.state.pop("pending", None)
        self.refresh(source)
        save_json(self.journal, pack(self.state))

    def _labels(self):
        snapshots = self.state["snapshots"]
        raw = self.state.get("labels")
        if isinstance(raw, list) and len(raw) == len(snapshots):
            return list(raw)
        return ["처음 상태"] + [f"편집 {i}" for i in range(1, len(snapshots))]

    @staticmethod
    def _action_label(action, result):
        name = result.get("name", "") if isinstance(result, dict) else ""
        mapping = {
            "set_field": f"글자 수정 · {name}",
            "set_style": f"크기·색 · {name}",
            "set_data": f"데이터 수정 · {name}",
            "swap": f"모양 변경 · {name}",
            "move": f"위치 이동 · {name}",
            "add": f"부품 추가 · {name}",
            "duplicate": f"부품 복제 · {name}",
            "remove": f"부품 빼기 · {name}",
            "layout": "추천 배치 적용",
            "rebind": "원본 표 수정",
            "refresh": "자료 교체",
            "detach": f"원본 표와 연결 끊기 · {name}",
            "connect": f"필터 연결 · {name}",
            "theme": f"테마 · {name}",
            "batch": f"다중 편집 · {name}",
            "autofix": f"품질 자동 보정 · {name}",
        }
        return mapping.get(action, f"편집 · {name}" if name else action)

    @property
    def source(self):
        return self.state["snapshots"][self.state["index"]]

    def refresh(self, source=None):
        source = read(self.draft) if source is None else source
        if digest(source) == digest(self.source):
            return False
        self.state = {"snapshots": [source], "labels": ["외부 변경 반영"],
                      "index": 0, "external": self.state["external"] + 1}
        save_json(self.journal, pack(self.state))
        return True

    def commit(self, next_state, action, detail):
        save_json(self.journal, pack({**self.state, "pending": next_state}))
        def unchanged():
            if self.refresh():
                raise ExternalChange("파일이 편집기 밖에서 바뀌었어요. 새 내용을 불러왔어요.")

        source = next_state["snapshots"][next_state["index"]]
        atomic(self.draft, source, verify=unchanged)
        self.state = next_state
        save_json(self.journal, pack(self.state))
        log = self.folder / "history.jsonl"
        with log.open("a", encoding="utf-8", newline="") as stream:
            stream.write(json.dumps({"time": time.time(), "action": action,
                                     "hash": digest(source), **detail}, ensure_ascii=False) + "\n")

    def _sync_payload(self):
        doc = Document(self.source)
        labels = self._labels()
        return {
            "version": digest(self.source),
            "html": self.source,
            "layout": layout.describe(doc),
            "inventory": inventory.inventory(doc),
            "theme": layout.theme_info(doc),
            "hasTable": bool(tables.load(doc)),
            "questions": questions.from_draft(doc),
            "external": self.state["external"],
            "index": self.state["index"],
            "undo": self.state["index"] > 0,
            "redo": self.state["index"] < len(self.state["snapshots"]) - 1,
            "history": [{"index": i, "label": label, "current": i == self.state["index"]}
                        for i, label in enumerate(labels)],
        }

    def api(self, action, data):
        if action in {"ping", "stop"}:
            return {}
        with self.lock:
            self.refresh()
            version = digest(self.source)
            state = {"version": version, "external": self.state["external"],
                     "index": self.state["index"],
                     "undo": self.state["index"] > 0,
                     "redo": self.state["index"] < len(self.state["snapshots"]) - 1}
            if action == "state":
                labels = self._labels()
                return {**state, "notes": notes_at(self.folder),
                        "questions": questions.from_draft(Document(self.source)),
                        "history": [{"index": i, "label": label, "current": i == self.state["index"]}
                                    for i, label in enumerate(labels)]}
            if action == "sync":
                return self._sync_payload()
            if action == "library":
                catalog = parts.catalog()
                items = {}
                for kind_id, meta in catalog.items():
                    items[kind_id] = {
                        "kind": kind_id,
                        "name": meta["name"],
                        "en": meta.get("en", ""),
                        "category": meta.get("category", "frame"),
                        "shape": meta.get("shape", "none"),
                        "variants": parts.previews(meta),
                    }
                doc_lib = Document(self.source)
                inv_lib = inventory.inventory(doc_lib)
                datasets = []
                seen_ds = set()
                for pid, node in doc_lib.parts.items():
                    src_meta = catalog.get(node.attrs.get("data-part"))
                    if not src_meta or src_meta["shape"] == "none":
                        continue
                    try:
                        flds, vals = parts.data(doc_lib, node)
                    except (TypeError, ValueError, AttributeError):
                        continue
                    ds_key = str(vals.get("item") or pid)
                    if ds_key in seen_ds:
                        continue
                    seen_ds.add(ds_key)
                    compatible = [
                        k for k, target_meta in catalog.items()
                        if target_meta["shape"] == src_meta["shape"]
                        and not parts.incompatibility(src_meta, target_meta, vals)
                    ]
                    p_inv = inv_lib.get(pid, {})
                    datasets.append({
                        "id": pid,
                        "key": ds_key,
                        "title": flds.get("title") or vals.get("label") or node.name,
                        "shape": src_meta["shape"],
                        "kind": src_meta["kind"],
                        "unit": str(vals.get("unit") or ""),
                        "summary": p_inv.get("summary", ""),
                        "sample": bool(vals.get("fake") or "가짜 데이터" in flds.get("asof", "")),
                        "given": bool(vals.get("given") and not vals.get("fake")),
                        "source": vals["source"].get("name") if isinstance(vals.get("source"), dict) else None,
                        "user_modified": bool(vals.get("user_modified")),
                        "compatible_kinds": compatible,
                    })
                return {"categories": parts.CATEGORIES, "catalog": items, "datasets": datasets}
            if action == "audit":
                import check
                findings = check.static(self.source)
                return {"findings": findings,
                        "fix": sum(f["level"] == "고쳐야 함" for f in findings),
                        "warn": sum(f["level"] != "고쳐야 함" for f in findings)}
            if action == "spec":
                import spec
                report = spec.collect(self.draft, self.source)
                base_parts = set(Document(self.state["snapshots"][0]).parts)
                cur_parts = set(Document(self.source).parts)
                return {"markdown": spec.markdown(report),
                        "diff": {"steps": self.state["index"],
                                 "added": len(cur_parts - base_parts),
                                 "removed": len(base_parts - cur_parts)},
                        "summary": {"name": report["name"], "parts": len(report["parts"]),
                                    "columns": report["grid"]["columns"],
                                    "layout": report["design"]["layout"],
                                    "mood": report["design"]["mood"],
                                    "density": report["design"]["density"]}}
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
            if action in {"table", "trace"}:
                stored = tables.load(doc)
                if not stored:
                    raise ValueError("이 시안에는 원본 표가 없어요.")
                links = {node.id: item for node, _, item in tables.bound(doc, stored)}
                if action == "table":
                    return {"tables": stored["tables"], "edits": stored.get("edits", []),
                            "formulas": {key: tables.explain(stored, item) for key, item in links.items()},
                            "filterable": tables.filterable_columns(stored)}
                if data["id"] not in links:
                    raise ValueError("원본 표와 연결된 부품이 아니에요.")
                return {**tables.trace(stored, links[data["id"]], data.get("at")),
                        "formula": tables.explain(stored, links[data["id"]])}
            if action == "view":
                return tables.view(self.source, data.get("filters", []))
            if action == "export-info":
                import export
                stored = tables.load(doc)
                if not stored:
                    return {"hasTable": False, "can_export": False, "reason": "이 시안에는 원본 표가 없어요.", "controls": [], "total_rows": 0}
                plan = export.plan_states(doc, stored, without=data.get("without", ()))
                return {"hasTable": True, **{k: v for k, v in plan.items() if k != "combinations"}}
            if action == "export-interactive":
                import export
                html, info = export.build_interactive(self.source, without=data.get("without", ()))
                return {"html": html, **info}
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
                stored = tables.load(doc)
                formula = next((tables.explain(stored, item) for linked, _, item in tables.bound(doc, stored)
                                if linked is node), None) if stored else None
                return {"name": node.name, "slot": node.attrs["data-slot"], "kind": kind["name"],
                        "variant": node.attrs["data-variant"], "fields": actual,
                        "values": values, "shape": kind["shape"], "formula": formula,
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
                return {"version": digest(self.source), "sync": self._sync_payload()}
            if action == "jump":
                index = data.get("index")
                if type(index) is not int or not 0 <= index < len(snapshots):
                    raise ValueError("이동할 편집 이력을 찾을 수 없어요.")
                if index != current:
                    self.commit({**self.state, "index": index}, "jump", {"index": index})
                return {"version": digest(self.source), "index": index, "label": self._labels()[index],
                        "sync": self._sync_payload()}
            if action == "autofix":
                source, fixed_count, summary = layout.autofix(self.source)
                if fixed_count == 0:
                    return {"fixed": 0, "summary": [], "version": digest(self.source), "sync": self._sync_payload()}
                result = {"name": f"{fixed_count}건", "selected": None, "fixed": fixed_count, "summary": summary}
                labels = self._labels()[:current + 1] + [self._action_label("autofix", result)]
                self.commit({**self.state, "index": current + 1, "labels": labels,
                             "snapshots": snapshots[:current + 1] + [source]}, "autofix", result)
                return {**result, "version": digest(self.source), "sync": self._sync_payload()}
            if action in {"layout-preview", "layout"}:
                hypothesis = data.get("hypothesis") if action == "layout-preview" else None
                source, applied_swaps = layout.apply_plan(
                    doc, data["plan"], swaps=data.get("swaps"), hypothesis=hypothesis
                )
                if action == "layout-preview":
                    return {
                        "html": source,
                        "swaps": applied_swaps,
                        "inventory": inventory.inventory(Document(source)),
                    }
                result = {
                    "name": "추천 배치·부품 변경" if applied_swaps else "추천 배치",
                    "selected": None,
                    "swaps": applied_swaps,
                }
            elif action == "theme":
                source, label = layout.restyle(doc, data.get("mood"), data.get("density"))
                result = {"name": label, "selected": None}
            elif action == "rebind":
                source, changed = tables.set_cells(self.source, data["edits"])
                result = {"name": "원본 표", "selected": data.get("selected"), "changed": changed}
            elif action == "refresh":
                do_apply = bool(data.get("apply", True))
                source, preview = tables.refresh_draft(
                    self.source, data["files"],
                    asof=data.get("asof"), given=bool(data.get("given")),
                    same_source=bool(data.get("same_source")), force=bool(data.get("force")),
                    apply_changes=do_apply, by=data.get("by", ()), sums=data.get("sums", ()),
                )
                if not do_apply:
                    return {**preview, "version": version}
                result = {**preview, "name": "자료 교체", "selected": data.get("selected")}
            elif action == "connect":
                source, result = tables.connect_control(self.source, data["id"], data.get("table"), data.get("column"))
            elif action == "detach":
                source, result = tables.detach(self.source, data["id"])
            elif action == "set_data":
                source, result = tables.edit_data(self.source, data["id"], **data.get("args", {}))
            elif action == "batch":
                source, result = layout.batch_edit(self.source, data.get("op"), data.get("ids"), **data.get("args", {}))
            else:
                source, result = edit(self.source, action, data["id"], **data.get("args", {}))
            if source != self.source:
                labels = self._labels()[:current + 1] + [self._action_label(action, result)]
                self.commit({**self.state, "index": current + 1,
                             "labels": labels,
                             "snapshots": snapshots[:current + 1] + [source]}, action, result)
            return {**result, "version": digest(self.source), "sync": self._sync_payload()}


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
                if not 0 < size <= 2_000_000:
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
                doc = Document(source)
                injection = (
                    f'<script id="dm-editor-config" type="application/json">'
                    + json.dumps({"mode": "draft", "token": server.token, "version": digest(source),
                                  "layout": layout.describe(doc), "inventory": inventory.inventory(doc),
                                  "theme": layout.theme_info(doc),
                                  "hasTable": bool(tables.load(doc)),
                                  "questions": questions.from_draft(doc),
                                  "ideas": read_ideas(server.editor.draft.with_suffix(".ideas.json")),
                                  "css": read(UI / "overlay.css"),
                                  "partsCSS": read(parts.ASSETS / "parts.css")}).replace("<", "\\u003c")
                    + '</script><script src="/ui/overlay.js" defer></script>'
                )
                # Appending avoids matching closing-tag text in a script or comment.
                self.send_body(200, source + injection, "text/html")
            elif route == "/ui/overlay.js":
                self.send_body(200, overlay_source(), "text/javascript")
            else:
                self.json(404, {"error": "이 파일을 찾을 수 없어요."})
        except IncludeChildren as error:
            self.json(400, {"error": str(error), "children": error.names})
        except ExternalChange as error:
            self.json(409, {"error": str(error)})
        except (KeyError, IndexError, TypeError, ValueError, OSError) as error:
            message = str(error) if isinstance(error, ValueError) else "이 작업을 마치지 못했어요."
            self.json(400, {"error": message})

    def do_GET(self):
        self.route()

    def do_POST(self):
        self.route(post=True)


def call(info, action, data, timeout):
    address = f"http://127.0.0.1:{info['port']}/api/{action}"
    request = urllib.request.Request(address, data=json.dumps(data).encode(), headers={
        "Content-Type": "application/json", "X-DM-Token": info["token"]})
    try:
        with LOOPBACK_OPENER.open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ValueError(json.load(error).get("error", "편집기가 요청을 처리하지 못했어요.")) from None


def control(info, action):
    try:
        return call(info, action, {}, .6)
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
