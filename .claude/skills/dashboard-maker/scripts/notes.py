
import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from editor import load_json, note_lock, notes_at, save_json, state_dir
from htmldoc import Document, align_draft_saved_text, align_saved_text, atomic, guard, read

SKIP = {".git", ".dashboard-maker", "node_modules", "dist", "build", "out", ".next",
        "coverage", "__pycache__", ".venv", ".vite"}
SOURCE_TYPES = {".html", ".htm", ".js", ".jsx", ".mjs", ".ts", ".tsx", ".vue", ".svelte",
                ".css", ".scss", ".py", ".astro", ".json"}


def folder_for(path):
    return state_dir(path) if path.is_file() else path / ".dashboard-maker"


def inventories(root, *, skip=SKIP):
    if root.is_file():
        yield root
        return
    for folder, dirs, names in os.walk(root):
        path = Path(folder)
        for name in names:
            item = path / name
            if not item.is_symlink() and not item.is_junction():
                yield item
        dirs[:] = [name for name in dirs if name not in skip
                   and not (path / name).is_symlink() and not (path / name).is_junction()]


def find_records(ids, at):
    if at:
        folders = [folder_for(at.resolve())]
    else:
        here = Path.cwd()
        folders = []
        for parent, dirs, _ in os.walk(here):
            current = Path(parent)
            if ".dashboard-maker" in dirs:
                state = current / ".dashboard-maker"
                folders.extend([state, *(item for item in state.iterdir()
                                         if item.is_dir() and not item.is_symlink())])
            dirs[:] = [name for name in dirs if name not in SKIP
                       and not (current / name).is_symlink() and not (current / name).is_junction()]
    results = {}
    for folder in folders:
        for note in notes_at(folder):
            key = note["id"]
            if key in ids:
                if key in results:
                    raise ValueError(f"{key} 메모가 여러 곳에 있어요. --at으로 시안이나 저장 폴더를 골라 주세요.")
                results[key] = (folder, note)
    missing = set(ids) - results.keys()
    if missing:
        raise ValueError("이 메모를 찾지 못했어요. " + ", ".join(sorted(missing)))
    return results


def listing(path, as_json):
    records = [note for note in notes_at(folder_for(path)) if note["status"] == "open"]
    source = read(path) if path.is_file() else None
    doc = Document(source) if source is not None else None
    for note in records:
        if doc and (node := doc.parts.get(note.get("part_id"))):
            note["file"] = str(path)
            note["lines"] = [source.count("\n", 0, node.start) + 1,
                             source.count("\n", 0, max(node.start, node.end - 1)) + 1]
    if as_json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return
    for note in records:
        print(f"[{note['id']}] {note['name']} ({note.get('part_id', note.get('tag', '부품'))}) · "
              f"{note['slot']} → {note['request']}")
        if "lines" in note:
            first, last = note["lines"]
            print(f"  {note['file']}:{first}-{last}")
        elif "path" in note:
            hints = [note["path"], note.get("testid"), note.get("element_id"), *note.get("classes", [])]
            print(f"  {note['location']} · " + " · ".join(filter(None, hints)))
            if note.get("source"):
                locate(note, Path(note["source"]), indent="  ")
            else:
                for message in react_messages(react_info(note)):
                    print("  " + message)


def react_info(note):
    info = note.get("react") or {}
    if isinstance(info, list):
        # Older notes mixed markup and component frames in a single list.
        chain = [item["name"] for item in info if item.get("name")]
        definition = next((item for item in info if not item.get("name") and item.get("file")), None)
        call_site = next((item for item in info if item.get("name") and item.get("file")), None)
        return {"chain": chain, "definition": definition, "call_site": call_site, "debug": "legacy"}
    return {"chain": [], "definition": None, "call_site": None, "debug": "none", **info}


def location_label(label, hint):
    row = f":{hint['line']}" if hint.get("line") else ""
    approximate = " (줄 번호 추정)" if row and hint.get("approximate") else ""
    return f"{label} · {hint['file']}{row}{approximate}"


def react_messages(info):
    if info["chain"]:
        yield "컴포넌트 · " + " → ".join(info["chain"])
    if info["debug"] == "unavailable":
        yield "React 디버그 위치 정보가 없어요. 화면 글자와 요소 단서로 찾아요."
    for key, label in [("definition", "정의 (화면 코드)"), ("call_site", "사용 위치")]:
        if info[key]:
            yield location_label(label, info[key])


def source_files(source):
    files = {}
    for path in inventories(source):
        if path.suffix.lower() not in SOURCE_TYPES and path != source:
            continue
        try:
            files[path] = read(path)
        except (OSError, UnicodeError):
            continue
    return files


def recorded_path(hint, root, files):
    if not hint:
        return None
    name = hint["file"].replace("\\", "/")
    if name.startswith(("http://", "https://", "file://")):
        url = urlsplit(name)
        name = unquote(url.path)
        if url.scheme != "file" or re.match(r"^/[A-Za-z]:/", name):
            name = name.lstrip("/")
    path = Path(name)
    # Only accept files from the source inventory.
    return next((candidate for candidate in (root / path, root / name.lstrip("/")) if candidate in files), None)


def source_hint(path, line=None, approximate=False):
    return {"file": path, "line": line, "approximate": approximate}


def definitions(files, name):
    declaration = re.compile(
        rf"(?:\b(?:function|class)\s+{name}(?![\w$])|"
        rf"\b(?:const|let|var)\s+{name}(?:\s*:[^\n=]+)?\s*=)"
    )
    return [(path, code.count("\n", 0, match.start()) + 1)
            for path, code in files.items() if path.suffix.lower() in {".js", ".jsx", ".mjs", ".ts", ".tsx"}
            for match in declaration.finditer(code)
            if not code[code.rfind("\n", 0, match.start()) + 1:match.start()].lstrip().startswith(("//", "*"))]


def jsx_uses(files, name):
    opening = re.compile(rf'<{name}(?=[\s/>])')
    # Consume quoted props, which can themselves contain ">".
    end = re.compile(r"""(?:[^>"']|"[^"]*"|'[^']*')*>""")
    for path, code in files.items():
        if path.suffix.lower() not in {".js", ".jsx", ".mjs", ".ts", ".tsx", ".mdx"}:
            continue
        for match in opening.finditer(code):
            start = code.rfind("\n", 0, match.start()) + 1
            if code[start:match.start()].lstrip().startswith(("//", "*", "/*")):
                continue
            tag = end.match(code, match.end())
            yield (path, code.count("\n", 0, match.start()) + 1, match.start() - start + 1,
                   code[match.end():tag.end()] if tag else "")


def matching_use(uses, path, hint, note):
    if path and hint.get("line") and not hint.get("approximate"):
        at_line = [use for use in uses if use[:2] == (path, hint["line"])]
        exact = [use for use in at_line if use[2] == hint.get("column")]
        if len(exact or at_line) == 1:
            return (exact or at_line)[0]
    words = visible_words(note)
    scopes = [use for use in uses if not path or use[0] == path]
    scored = [(sum(bool(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", use[3].casefold()))
                   for word in words), use) for use in scopes]
    ranked = sorted(scored, key=lambda item: -item[0])
    if len(scopes) == 1 or (ranked and ranked[0][0] and ranked[0][0] > ranked[1][0]):
        return ranked[0][1]
    return None


def visible_words(note):
    return set(re.findall(r"[가-힣]{2,}|[^\W\d_]{3,}", note.get("text", "").casefold()))


def component_locations(info, files, root, note):
    definition = info["definition"]
    path = recorded_path(definition, root, files)
    name = info["chain"][0] if info["chain"] and info["debug"] != "unavailable" else ""
    name = name if re.fullmatch(r"[A-Za-z_$][\w$]*", name) else ""
    declarations = definitions(files, re.escape(name)) if name else []
    if path:
        in_file = [row for candidate, row in declarations if candidate == path]
        if not definition.get("approximate"):
            definition = source_hint(path, definition.get("line"))
        elif len(in_file) == 1:
            definition = source_hint(path, in_file[0])
        else:
            definition = source_hint(path, definition.get("line"), approximate=True)
    elif len(declarations) == 1:
        definition = source_hint(*declarations[0])
    else:
        return None

    uses = list(jsx_uses(files, re.escape(name))) if name else []
    call_site = info["call_site"]
    call_path = recorded_path(call_site, root, files)
    chosen = matching_use(uses, call_path, call_site, note)
    if chosen:
        call_site = source_hint(*chosen[:2])
    elif len(uses) > 1:
        call_site = None
    elif call_path:
        call_site = {**call_site, "file": call_path}
    return {**info, "definition": definition, "call_site": call_site}, uses, chosen


def locate(note, source, *, indent=""):
    def emit(message):
        print(indent + message)

    source = source.resolve()
    location = Path(note.get("location", ""))
    if location.is_file():
        source = location
    files = source_files(source)
    info = react_info(note)
    matches = component_locations(info, files, source.parent if source.is_file() else source, note)
    if matches:
        info, uses, chosen = matches
        for message in react_messages(info):
            emit(message)
        if len(uses) > 1:
            emit(f"이 컴포넌트를 {len(uses)}곳에서 사용해요. 정의를 고치면 모두 바뀌어요.")
            if not chosen:
                for path, row, _, _ in uses[:8]:
                    emit(f"사용 후보 · {path}:{row}")
                emit("하나로 좁힐 수 없음")
                return 2
        return 0

    for message in react_messages(info):
        emit(message)
    phrases = {word: 2 for word in visible_words(note)}
    for text, weight in [(item, 2) for item in note.get("classes", [])] + [
        (note.get("text"), 6), (note.get("testid"), 8), (note.get("element_id"), 5)
    ]:
        if text and len(text) > 1:
            phrases[text.casefold()] = weight
    ranked = []
    for path, code in files.items():
        folded = code.casefold().splitlines()
        for index, line in enumerate(folded):
            if re.match(r"\s*import\b", line):
                continue
            direct = sum(weight for text, weight in phrases.items() if text in line)
            if direct:
                window = "\n".join(folded[max(0, index - 2):index + 3])
                score = direct + sum(weight for text, weight in phrases.items() if text in window) / 2
                ranked.append((score, path, index + 1))
    ranked.sort(key=lambda item: (-item[0], str(item[1]), item[2]))
    for score, path, row in ranked[:8]:
        emit(f"{score:g} · {path}:{row}")
    if not ranked or len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= max(1, ranked[0][0] * .15):
        emit("하나로 좁힐 수 없음")
        return 2
    return 0


def draft_check(action, draft, ids):
    folder = state_dir(draft)
    notes = {note["id"]: note for note in notes_at(folder)}
    if not ids or not set(ids) <= notes.keys():
        raise ValueError("이 시안에 있는 메모 번호를 골라 주세요.")
    snapshot = folder / "note-begin.json"
    if action == "begin":
        source = read(draft)
        doc = Document(source)
        targets = [notes[key]["part_id"] for key in ids]
        if any(key not in doc.parts for key in targets):
            raise ValueError("메모가 가리키는 부품을 찾지 못했어요.")
        save_json(snapshot, {"ids": sorted(ids), "source": source, "targets": targets})
        print("수정 전 시안을 보관했어요.")
        return 0
    state = load_json(snapshot, {})
    if state.get("ids") != sorted(ids):
        raise ValueError("먼저 같은 메모 번호로 begin을 실행해 주세요.")
    rejected = draft.read_bytes() if draft.exists() else None
    try:
        if rejected is None:
            raise ValueError("수정한 시안 파일을 찾지 못했어요.")
        converted = align_draft_saved_text(state["source"], rejected.decode("utf-8"), state["targets"])
        count = guard(state["source"], converted, state["targets"])
    except ValueError as error:
        print(error)
        if rejected is not None:
            with tempfile.NamedTemporaryFile("wb", dir=folder, prefix="rejected-",
                                             suffix=draft.suffix, delete=False) as backup:
                backup.write(rejected)
            print(f"적용하지 않은 시안을 보관했어요. {backup.name}")
        atomic(draft, state["source"])
        print("수정 전 시안으로 되돌렸어요.")
        return 1
    if converted.encode("utf-8") != rejected:
        atomic(draft, converted)
    print(f"고른 부품을 확인했어요. 나머지 {count}개 부품은 그대로예요.")
    return 0


def snapshot_file(source):
    return source.parent / ".dashboard-maker" / "file-begin.json" if source.is_file() else (
        source / ".dashboard-maker" / "file-begin.json")


def file_begin(source, ranges):
    before = {str(path): path.read_bytes() for path in inventories(source, skip={".dashboard-maker"})}
    scope = {}
    for item in ranges:
        match = re.fullmatch(r"(.+):([1-9]\d*)-([1-9]\d*)", item)
        if not match:
            raise ValueError("파일 경로:시작 줄-끝 줄 형식으로 알려 주세요.")
        candidate = Path(match[1])
        if not candidate.is_absolute():
            candidate = (source.parent if source.is_file() else source) / candidate
        if candidate.is_symlink() or candidate.is_junction():
            raise ValueError("바로 가기가 아닌 파일을 골라 주세요.")
        path = str(candidate.resolve())
        start, end = map(int, match.groups()[1:])
        if path not in before or end < start or end > len(before[path].decode("utf-8").splitlines()):
            raise ValueError(f"원본 범위에서 줄을 찾을 수 없어요. {item}")
        scope.setdefault(path, []).append([start, end])
    save_json(snapshot_file(source), {path: {"hash": hashlib.sha256(value).hexdigest(),
                                             "bytes": base64.b64encode(value).decode("ascii"),
                                             "ranges": scope.get(path, [])}
                                      for path, value in before.items()})
    print("수정 전 파일을 보관했어요.")
    return 0


def restore_file(path, value):
    try:
        atomic(path, value.decode("utf-8"))
    except UnicodeDecodeError:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(value)
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def file_check(source):
    before = load_json(snapshot_file(source), None)
    if before is None:
        raise ValueError("먼저 begin --files로 수정할 줄을 골라 주세요.")
    after = {str(path): path.read_bytes() for path in inventories(source, skip={".dashboard-maker"})}
    changed, outside, converted = [], [], {}
    for name in sorted(before.keys() | after.keys()):
        previous, current = before.get(name), after.get(name)
        if previous and current is not None and previous["hash"] == hashlib.sha256(current).hexdigest():
            continue
        changed.append(name)
        if not previous or current is None or not previous["ranges"]:
            outside.append(name)
        try:
            old_text = base64.b64decode(previous["bytes"]).decode("utf-8") if previous else ""
            new_text = current.decode("utf-8") if current is not None else ""
            if name not in outside:
                aligned = align_saved_text(old_text, new_text)
                if aligned != new_text:
                    converted[name] = aligned
                new_text = aligned
            old, new = old_text.splitlines(keepends=True), new_text.splitlines(keepends=True)
        except UnicodeDecodeError:
            print(f"{name} · 내용이 바뀌었어요.")
            if name not in outside:
                outside.append(name)
            continue
        for line in difflib.unified_diff(old, new, fromfile=name, tofile=name):
            print(line, end="" if line.endswith("\n") else "\n")
        if name in outside:
            continue
        for op, start, end, _, _ in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
            if op != "equal" and not any(first <= start + 1 and max(start + 1, end) <= last
                                         for first, last in previous["ranges"]):
                outside.append(name)
                break
    if outside:
        print("고른 줄 밖이 바뀌어서 적용하지 않았어요. " + ", ".join(outside))
        folder = snapshot_file(source).parent
        root = source.parent if source.is_file() else source
        backup = Path(tempfile.mkdtemp(dir=folder, prefix="rejected-"))
        for name in changed:
            if name in after:
                restore_file(backup / Path(name).relative_to(root), after[name])
        print(f"적용하지 않은 파일을 보관했어요. {backup}")
        for name in changed:
            path = Path(name)
            if name in before:
                restore_file(path, base64.b64decode(before[name]["bytes"]))
            else:
                path.unlink()
        return 1
    for name, text in converted.items():
        atomic(Path(name), text)
    print("고른 줄만 바뀌었어요.")
    return 0


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="화면 편집 메모")
    commands = parser.add_subparsers(dest="action", required=True)
    listing_parser = commands.add_parser("list")
    listing_parser.add_argument("location", type=Path)
    listing_parser.add_argument("--json", action="store_true")
    locate_parser = commands.add_parser("locate")
    locate_parser.add_argument("id")
    locate_parser.add_argument("--source", type=Path, required=True)
    locate_parser.add_argument("--at", type=Path)
    done = commands.add_parser("done")
    done.add_argument("ids", nargs="+")
    done.add_argument("--at", type=Path)
    for action in ("begin", "check"):
        other = commands.add_parser(action)
        other.add_argument("items", nargs="*")
        other.add_argument("--files", nargs="*", metavar="파일:시작-끝")
        other.add_argument("--source", type=Path)
    args = parser.parse_args(argv)
    if args.action == "list":
        listing(args.location.resolve(), args.json)
    elif args.action == "locate":
        note = find_records([args.id], args.at)[args.id][1]
        return locate(note, args.source)
    elif args.action == "done":
        found = find_records(args.ids, args.at)
        for folder in {entry[0] for entry in found.values()}:
            ids = {key for key, entry in found.items() if entry[0] == folder}
            with note_lock(folder):
                records = notes_at(folder)
                for note in records:
                    if note["id"] in ids:
                        note["status"] = "done"
                save_json(folder / "notes.json", records)
        print("메모를 처리했다고 표시했어요.")
    elif args.files is not None:
        if not args.source or args.items or (args.action == "begin" and not args.files):
            raise ValueError("--source와 수정할 파일의 줄 범위를 알려 주세요.")
        source = args.source.resolve(strict=True)
        return file_begin(source, args.files) if args.action == "begin" else file_check(source)
    elif args.items:
        return draft_check(args.action, Path(args.items[0]).resolve(), args.items[1:])
    else:
        raise ValueError("시안과 메모 번호를 알려 주세요.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
