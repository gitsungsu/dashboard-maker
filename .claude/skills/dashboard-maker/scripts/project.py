"""Save the dashboard workflow in the project folder."""
import argparse
import re
import sys
import time
import unicodedata
import webbrowser
from html import escape
from pathlib import Path
from urllib.parse import quote

import drafts
import editor
from htmldoc import Document, atomic, digest, read

ROOT = "대시보드 시안"
STATE = ".dashboard-maker/project.json"
PLAN = "계획.json"
COMPARE = "비교.html"
CHOSEN = "시안.html"


def state(folder):
    return editor.load_json(folder / STATE, {})


def save(folder, info):
    editor.save_json(folder / STATE, {**info, "recent": time.time_ns()})


def child(folder, filename):
    path = folder / filename
    if path.resolve() != path.absolute():
        raise ValueError("프로젝트 안의 실제 파일을 사용해 주세요.")
    return path


def project_name(name):
    name = unicodedata.normalize("NFC", name).strip()
    if (not name or len(name) > 80 or name in {".", ".."} or name.endswith(".")
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or Path(name).is_reserved()
            or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *", name.split(".")[0])):
        raise ValueError("폴더 이름으로 쓸 수 있는 이름을 적어 주세요.")
    return name


def resolve(root, name=None):
    if name:
        folder = child(root, project_name(name))
    else:
        folders = [(state(path).get("recent", 0), path) for path in root.iterdir()
                   if path.is_dir() and path.resolve() == path and child(path, STATE).is_file()] if root.is_dir() else []
        folder = max(folders, default=(0, None))[1]
    if folder is None or not child(folder, STATE).is_file():
        raise ValueError("작업 중인 대시보드가 없어요. 먼저 이름을 정해 주세요.")
    return folder


def draft_name(number):
    return f"시안 {number}.html"


def store_draft(folder, name, text, previous):
    path = child(folder, name)
    if path.exists():
        old = read(path)
        if old == text:
            return
        if digest(old) != previous:
            index = 1
            while True:
                backup = child(folder, f"{path.stem} 보관 {index}.html")
                if not backup.exists():
                    atomic(backup, old)
                    print(f"편집한 시안을 {backup.name}에 보관했어요.")
                    break
                index += 1
    def verify():
        if path.exists() and read(path) != old:
            raise ValueError("시안이 방금 바뀌었어요. 편집을 마치고 다시 실행해 주세요.")
    if not path.exists():
        old = None
    atomic(path, text, verify=verify)


def comparison(plan):
    cards = []
    for i, draft in enumerate(plan["drafts"], 1):
        name, diff, good, trade = (escape(draft[key]) for key in ("name", "difference", "good", "tradeoff"))
        href = quote(draft_name(i))
        cards.append(f"""<article><h2>{i}번 · {name}</h2>
<p>{diff}</p><div class="preview"><iframe title="{i}번 {name}" src="{href}"></iframe></div>
<dl><dt>이럴 때 좋아요</dt><dd>{good}</dd><dt>아쉬운 점</dt><dd>{trade}</dd></dl>
<a href="{href}" target="_blank" rel="noopener">큰 화면으로 보기</a></article>""")
    return """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>대시보드 시안 비교</title>
<style>
:root { color-scheme: light dark; --ink:light-dark(#242a30,#eef1f4); --paper:light-dark(#fff,#23282d); --edge:light-dark(#d5dce1,#4a535b); }
body { margin:0; background:light-dark(#f0f3f5,#191e23); color:var(--ink); font:16px/1.55 "맑은 고딕",system-ui,sans-serif; word-break:keep-all; }
main { max-width:1560px; margin:auto; padding:24px; }
h1 { font-size:28px; margin:0; }
h2 { font-size:20px; margin:0; }
p { margin:8px 0 16px; }
.grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px; }
article { display:flex; flex-direction:column; min-width:0; background:var(--paper); border:1px solid var(--edge); border-radius:12px; padding:16px; }
article > p { min-height:48px; }
.preview { position:relative; overflow:hidden; border:1px solid var(--edge); border-radius:8px; height:416px; }
iframe { border:0; position:absolute; inset:0; transform-origin:top left; }
dl { display:grid; grid-template-columns:112px minmax(0,1fr); gap:8px; margin:16px 0; }
dt { font-weight:600; }
dd { margin:0; }
a { display:inline-block; align-self:start; margin-top:auto; padding:8px 12px; border:1px solid var(--edge); border-radius:8px; color:inherit; }
@media(max-width:850px) { main { padding:12px; } .grid { grid-template-columns:1fr; } article > p { min-height:0; } .preview { height:440px; } }
</style></head><body><main><h1>""" + escape(plan["name"]) + """ 시안 비교</h1>
<p>마음에 드는 번호를 채팅에 적어 주세요.</p><div class="grid">
""" + "\n".join(cards) + """
</div></main><script>
const mobile = matchMedia('(max-width:850px)');
const refresh = () => document.querySelectorAll('.preview').forEach(box => {
  const frame = box.firstElementChild;
  const width = mobile.matches ? box.clientWidth : Math.max(900, box.clientWidth);
  const scale = box.clientWidth / width;
  frame.style.width = width + 'px';
  frame.style.height = box.clientHeight / scale + 'px';
  frame.style.transform = 'scale(' + scale + ')';
});
new ResizeObserver(refresh).observe(document.querySelector('main'));
refresh();
</script></body></html>
"""


def build(folder, plan_path):
    import json
    plan = drafts.validate(json.loads(read(plan_path)))
    rendered = {draft_name(i): drafts.draft_page(plan, draft) for i, draft in enumerate(plan["drafts"], 1)}
    with editor.file_lock(child(folder, ".dashboard-maker/project.lock")):
        info = state(folder)
        for name, source in rendered.items():
            store_draft(folder, name, source, info.get("built", {}).get(name))
        atomic(child(folder, PLAN), json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        atomic(child(folder, COMPARE), comparison(plan))
        save(folder, {**info, "stage": "compared", "chosen": None,
                      "built": {name: digest(source) for name, source in rendered.items()}})
    print(folder / COMPARE)


def pending(folder, chosen):
    files = [chosen, *[folder / draft_name(i) for i in range(1, 4)]]
    return [(path.name, note) for path in files for note in editor.notes_at(editor.state_dir(path))
            if note.get("status") != "done"]


def confirm(folder, info, force):
    import check
    import spec
    if not info.get("chosen"):
        raise ValueError("먼저 비교 화면에서 시안을 골라 주세요.")
    chosen = child(folder, CHOSEN)
    open_notes = pending(folder, chosen)
    for name, note in open_notes:
        print(f"{name} · {note['id']} · {note['name']} ({note['slot']}) · {note['request']}")
    if open_notes and not force:
        raise ValueError("아직 열린 메모가 있어요. 적용하거나 그대로 확정할지 골라 주세요.")
    source = read(chosen)
    findings, skipped = check.inspect(chosen, source)
    check.report(findings, skipped)
    if any(item["level"] == "고쳐야 함" for item in findings) and not force:
        raise ValueError("고쳐야 할 점이 있어요. 수정하거나 그대로 확정할지 골라 주세요.")
    spec.write(chosen, source=source, decisions={"confirmed_with_findings": bool(force and (findings or open_notes)),
                                                "findings": findings,
                                                "open_notes": [note for _, note in open_notes]})
    save(folder, {**info, "stage": "confirmed", "confirmed_hash": digest(source)})
    print(folder / "설계서.md")
    print(folder / "설계서.json")


def refresh(folder, info, args):
    import json
    import tables
    if not info.get("chosen") or not child(folder, CHOSEN).is_file():
        raise ValueError("아직 고른 시안이 없어요. 계획.json의 표를 바꾼 뒤 build를 실행해 주세요.")
    chosen = child(folder, CHOSEN)
    source = read(chosen)
    doc = Document(source)
    data = tables.load(doc)
    if not data:
        raise ValueError("이 시안에는 원본 표가 없어요.")
    table_keys = list(data["tables"].keys())
    file_texts = {}
    for spec_item in args.files:
        if "=" in spec_item:
            t_key, file_str = spec_item.split("=", 1)
            t_key = t_key.strip()
            file_path = Path(file_str)
        else:
            if len(table_keys) != 1:
                raise ValueError(f"표가 여러 개예요. ‘표이름=파일’ 형식으로 적어 주세요. 가능한 이름: {', '.join(table_keys)}")
            t_key = table_keys[0]
            file_path = Path(spec_item)
        if not file_path.is_file():
            raise ValueError(f"파일을 찾을 수 없어요: {file_path}")
        file_texts[t_key] = tables.decode(file_path.read_bytes())

    if not args.apply:
        _, preview = tables.refresh_draft(
            source, file_texts, asof=args.asof, given=args.given,
            same_source=args.same_source, force=args.force,
            apply_changes=False, by=args.by, sums=args.sum,
        )
        print(json.dumps(preview, ensure_ascii=False, indent=2) if args.json else tables.format_refresh_preview(preview, applied=False))
        return

    payload = {
        "files": file_texts,
        "asof": args.asof,
        "given": args.given,
        "same_source": args.same_source,
        "force": args.force,
        "apply": True,
        "by": args.by,
        "sums": args.sum,
    }
    running = editor.existing(editor.state_dir(chosen) / "lock.json")
    if running:
        version = editor.call(running, "state", {}, 10)["version"]
        result = editor.call(running, "refresh", {"version": version, **payload}, 30)
    else:
        session = editor.Editor(chosen)
        result = session.api("refresh", {"version": digest(session.source), **payload})
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else tables.format_refresh_preview(result, applied=True))


def main(argv=None, *, cwd=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="대시보드 시안 프로젝트")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("new").add_argument("name")
    for action in ("build", "compare", "choose", "status", "edit", "confirm", "refresh"):
        cmd = commands.add_parser(action)
        cmd.add_argument("--project", metavar="이름")
        if action == "build":
            cmd.add_argument("plan", type=Path)
        elif action == "compare":
            cmd.add_argument("--open", action="store_true")
        elif action == "choose":
            cmd.add_argument("draft", type=int, choices=(1, 2, 3))
        elif action == "edit":
            cmd.add_argument("draft", nargs="?", type=int, choices=(1, 2, 3))
            cmd.add_argument("--no-browser", action="store_true")
        elif action == "confirm":
            cmd.add_argument("--force", action="store_true")
        elif action == "refresh":
            cmd.add_argument("files", nargs="+", help="CSV 파일 또는 표이름=파일")
            cmd.add_argument("--asof", required=True, help="새 자료의 기준 시점")
            cmd.add_argument("--apply", action="store_true", help="미리보기 대신 실제로 적용해요.")
            cmd.add_argument("--given", action="store_true", help="사용자가 건넨 받은 자료로 표시해요.")
            cmd.add_argument("--same-source", action="store_true", help="공개 자료와 같은 출처임을 확인해요.")
            cmd.add_argument("--force", action="store_true", help="새 자료에 없는 조건 값을 확인하고 적용해요.")
            cmd.add_argument("--by", nargs="+", default=[], help="묶을 열")
            cmd.add_argument("--sum", nargs="+", default=[], help="더할 숫자 열")
            cmd.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        root = child((cwd or Path.cwd()).resolve(), ROOT)
        if args.action == "new":
            folder = child(root, project_name(args.name))
            folder.mkdir(parents=True, exist_ok=False)
            save(folder, {"stage": "new", "chosen": None})
            print(folder)
            return 0
        folder = resolve(root, args.project)
        info = state(folder)
        if args.action == "build":
            build(folder, args.plan)
        elif args.action == "status":
            stage = {"new": "계획 작성 전", "compared": "시안 선택 전",
                     "chosen": "편집 중", "confirmed": "확정했어요"}[info["stage"]]
            if info["stage"] == "confirmed" and digest(read(child(folder, CHOSEN))) != info["confirmed_hash"]:
                stage = "확정 뒤 시안이 바뀌었어요. 다시 검사하고 확정해 주세요."
            print(f"{folder}\n{stage}" + (f" · {info['chosen']}번 선택" if info.get("chosen") else ""))
        elif args.action == "compare":
            page = child(folder, COMPARE)
            if not page.is_file():
                raise ValueError("먼저 시안 3개를 만들어 주세요.")
            with editor.file_lock(child(folder, ".dashboard-maker/project.lock")):
                save(folder, state(folder))
            print(page)
            if args.open and not webbrowser.open(page.as_uri()):
                print("비교 화면을 열지 못했어요. 위 파일을 브라우저에서 열어 주세요.")
        elif args.action == "choose":
            with editor.file_lock(child(folder, ".dashboard-maker/project.lock")):
                info = state(folder)
                picked = child(folder, draft_name(args.draft))
                if not picked.is_file():
                    raise ValueError("먼저 시안 3개를 만들어 주세요.")
                source = read(picked)
                store_draft(folder, CHOSEN, source, info.get("chosen_hash"))
                save(folder, {**info, "stage": "chosen", "chosen": args.draft, "chosen_hash": digest(source)})
            print(folder / CHOSEN)
        elif args.action == "edit":
            if info.get("chosen"):
                name = CHOSEN
            elif args.draft and child(folder, draft_name(args.draft)).is_file():
                name = draft_name(args.draft)
            elif info.get("built"):
                print("어느 시안을 열까요? 1번, 2번, 3번 중 골라 주세요.")
                return 2
            else:
                print("아직 열 시안이 없어요. 화면 파일이나 주소가 있으면 그 화면을 열 수 있어요.")
                return 2
            with editor.file_lock(child(folder, ".dashboard-maker/project.lock")):
                save(folder, state(folder))
            editor.main(["open", str(child(folder, name)), "--daemon"] + (["--no-browser"] if args.no_browser else []))
        elif args.action == "refresh":
            refresh(folder, info, args)
        else:
            with editor.file_lock(child(folder, ".dashboard-maker/project.lock")):
                confirm(folder, state(folder), args.force)
    except FileExistsError:
        print("같은 이름의 폴더가 이미 있어요.", file=sys.stderr)
        return 1
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

