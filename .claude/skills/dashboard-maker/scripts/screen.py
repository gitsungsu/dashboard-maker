
import argparse
import json
import math
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import unquote, urlsplit

import inventory
import parts
from editor import UI, load_json, notes_at, overlay_source, read_ideas, save_json, save_note
from htmldoc import read

MASK = "input,textarea,select,[contenteditable],[role=textbox]"

ANNOTATION = """({rect, request, change}) => {
  const host = document.createElement('dashboard-maker-capture');
  host.style.cssText = 'all:initial;position:fixed;inset:0;z-index:2147483647;pointer-events:none';
  const root = host.attachShadow({mode:'open'});
  const outline = document.createElement('div');
  outline.style.cssText = 'position:fixed;box-sizing:border-box;outline:3px solid #25a791';
  Object.assign(outline.style, {left:rect.x+'px',top:rect.y+'px',width:rect.width+'px',height:rect.height+'px'});
  const caption = document.createElement('div');
  caption.style.cssText = 'position:fixed;bottom:8px;right:8px;max-width:min(600px,90vw);max-height:40vh;overflow:hidden;padding:12px;background:#18352f;color:#fff;border-radius:6px;font:14px/1.5 system-ui;white-space:pre-wrap;overflow-wrap:anywhere';
  caption.textContent = '요청 · ' + request + (change ? '\\n미리보기 · '+change : '');
  root.append(outline,caption);
  document.documentElement.append(host);
  return host;
}"""


def preview_data(patch):
    if not isinstance(patch, dict):
        return None
    safe = {}
    if isinstance(patch.get("text"), str):
        safe["text"] = patch["text"][:3000]
    if patch.get("kind") and patch.get("variant"):
        meta = parts.catalog().get(patch["kind"], {})
        variant = next((v for v in meta.get("variants", []) if v["id"] == patch["variant"]), None)
        if variant:
            safe.update(kind=patch["kind"], variant=variant["id"], shape=variant["name"])
    from htmldoc import STYLE_RULES
    style = patch.get("style", {})
    safe["style"] = {key: value for key, value in style.items()
                     if key in {"color", "background", "min-height", "font-size"}
                     and (value == "" or re.fullmatch(STYLE_RULES[key], value))}
    return safe if safe.get("style") or len(safe) > 1 else None


def display_preview(patch, name, slot):
    if patch and patch.get("kind"):
        return {**patch, "html": parts.render(patch["kind"], patch["variant"], part_id="preview",
                                            name=name, slot=slot)}
    return patch


def capture(page, data, folder, request, preview):
    rect = data["capture"]
    if not all(isinstance(rect.get(k), (int, float)) and math.isfinite(rect[k])
               for k in ("x", "y", "width", "height")):
        raise ValueError("고른 부품을 화면에서 찾을 수 없어요.")
    dimensions = page.evaluate("({width: innerWidth, height: innerHeight, x: scrollX, y: scrollY})")
    left, top = max(0, rect["x"]), max(0, rect["y"])
    right = min(dimensions["width"], rect["x"] + rect["width"])
    bottom = min(dimensions["height"], rect["y"] + rect["height"])
    if right - left < 1 or bottom - top < 1:
        raise ValueError("고른 부품을 화면 안으로 옮겨 주세요.")
    shots = folder / "captures"
    shots.mkdir(parents=True, exist_ok=True)
    stamp = uuid.uuid4().hex[:12]
    element, viewport = shots / f"{stamp}-element.png", shots / f"{stamp}-viewport.png"
    masks = [frame.locator(MASK) for frame in page.frames]
    page.screenshot(path=element, mask=masks, mask_color="#152522",
                    clip={"x": left + dimensions["x"], "y": top + dimensions["y"],
                          "width": right - left, "height": bottom - top})
    change = ""
    if preview:
        labels = {"color": "글자 색", "background": "바탕 색",
                  "min-height": "최소 높이", "font-size": "글자 크기"}
        style = [f"{labels[key]} {value or '기본값'}" for key, value in preview["style"].items()]
        change = " · ".join(filter(None, [preview.get("shape"), preview.get("text"), *style]))
    handle = page.evaluate_handle(ANNOTATION, {"rect": rect, "request": request[:300], "change": change[:300]})
    try:
        page.screenshot(path=viewport, mask=masks, mask_color="#152522")
    finally:
        handle.evaluate("(node) => node.remove()")
        handle.dispose()
    return {"element": str(element), "viewport": str(viewport)}


def launch(target, *, source=None, out=None, headless=False, ideas=None):
    from playwright.sync_api import sync_playwright

    target = str(target)
    parsed = urlsplit(target)
    is_file = parsed.scheme.lower() not in {"http", "https"}
    file = Path(target).resolve(strict=True) if is_file else None
    address = file.as_uri() if file else target
    out = Path(out).resolve() if out else Path.cwd()
    folder = out / ".dashboard-maker"
    profile = folder / "chromium"
    preferences = profile / "Default" / "Preferences"
    settings = load_json(preferences, {})
    settings["credentials_enable_service"] = False
    settings.setdefault("profile", {})["password_manager_enabled"] = False
    settings.setdefault("autofill", {}).update(profile_enabled=False, credit_card_enabled=False)
    save_json(preferences, settings)

    def same_screen(url):
        actual = urlsplit(url)
        if file:
            return actual.scheme == "file" and actual.netloc == urlsplit(address).netloc and (
                unquote(actual.path) == unquote(urlsplit(address).path))
        return (actual.scheme, actual.hostname, actual.port) == (parsed.scheme, parsed.hostname, parsed.port)

    playwright = sync_playwright().start()
    try:
        context = playwright.chromium.launch_persistent_context(
            str(profile), headless=headless, bypass_csp=True, viewport=None if not headless else
            {"width": 1200, "height": 800})
    except Exception:
        playwright.stop()
        raise

    observed = []

    def action(binding, name, data):
        page = binding["page"]
        url = page.url
        if binding["frame"] != page.main_frame or not same_screen(url):
            return {"error": "처음 연 화면에서 편집기를 사용해 주세요."}
        try:
            catalog = parts.catalog()
            if name == "inventory":
                profiles = [inventory.visible(item, catalog) for item in data["items"][:36]]
                observed[:] = profiles
                return profiles
            if name == "catalog":
                return catalog
            if name in {"render", "variants"}:
                kind = catalog[data["kind"]]
                if name == "variants":
                    return parts.previews(kind)
                variant = next(v for v in kind["variants"] if v["id"] == data["variant"])
                return {"name": variant["name"], "html": parts.render(
                    kind["kind"], variant["id"], part_id="preview",
                    name=data["name"], slot=data["slot"])}
            location = str(file) if file else url
            records = notes_at(folder)
            pending = folder / "previews.json"
            previews = load_json(pending, {})
            if name == "preview":
                page_items = previews.setdefault(location, {})
                info = data["element"]
                patch = preview_data(data.get("preview"))
                if patch:
                    page_items[info["path"]] = {
                        "path": info["path"], "name": info["name"], "slot": info["slot"],
                        "preview": patch,
                    }
                else:
                    page_items.pop(info["path"], None)
                save_json(pending, previews)
                return {}
            if name == "state":
                page_items = previews.get(location, {})
                return {"notes": [{**note, "preview": display_preview(
                    note.get("preview"), note["name"], note["slot"])}
                    for note in records if note.get("location") == location],
                    "previews": [{**item, "preview": display_preview(
                        item["preview"], item["name"], item["slot"])} for item in page_items.values()]}
            if name != "note":
                return {"error": "이 작업을 할 수 없어요."}
            request = data["request"].strip()[:3000]
            if not request:
                raise ValueError("메모를 적어 주세요.")
            preview = preview_data(data.get("preview"))
            info = data["element"]
            captures = capture(page, data, folder, request, preview)
            fields = ("name", "slot", "path", "testid", "element_id", "classes", "tag", "text",
                      "outerHTML", "rect", "viewport", "react")
            note = save_note(folder, {**{key: info[key] for key in fields}, "location": location,
                                      "source": str(Path(source).resolve()) if source else None,
                                      "request": request, "preview": preview, "screenshots": captures})
            return {**note, "preview": display_preview(preview, note["name"], note["slot"])}
        except (ValueError, TypeError, KeyError, AttributeError, StopIteration, OSError) as error:
            return {"error": str(error) if isinstance(error, ValueError) else "메모를 저장하지 못했어요."}

    config = {"mode": "screen", "ideas": read_ideas(ideas), "css": read(UI / "overlay.css"),
              "partsCSS": read(parts.ASSETS / "parts.css")}
    if file:
        context.route(re.compile(r"^https?://"), lambda route: route.abort())
    context.expose_binding("__dmAction", action)
    context.add_init_script("""
(() => {
  const first = new URL(%s);
  if (window.top !== window || (first.protocol === "file:"
      ? location.protocol !== "file:" || first.pathname !== location.pathname
      : location.origin !== first.origin)) return;
  const boot = () => { window.__dmConfig = %s;
%s
%s
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, {once:true});
  else boot();
})();
""" % (json.dumps(address), json.dumps(config, ensure_ascii=False), read(UI / "react_source.js"),
       overlay_source()))
    page = context.pages[0] if context.pages else context.new_page()
    try:
        page.goto(address, wait_until="domcontentloaded")
    except Exception:
        context.close()
        playwright.stop()
        raise
    page._dashboard_inventory = observed
    page._dashboard_playwright = playwright
    return page


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="다른 화면에서 부품을 고르고 메모를 남겨요.")
    parser.add_argument("target")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--ideas", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--inspect", action="store_true", help="보이는 데이터 요약을 출력하고 닫아요.")
    args = parser.parse_args()
    page = launch(args.target, source=args.source, out=args.out,
                  headless=args.headless or args.inspect, ideas=args.ideas)
    try:
        if args.inspect:
            for _ in range(30):
                page.wait_for_timeout(150)
                if any(row["suggestions"] for row in page._dashboard_inventory):
                    break
            print(json.dumps(page._dashboard_inventory, ensure_ascii=False, indent=2))
            page.context.close()
            return
        print("브라우저에서 화면을 열었어요.", flush=True)
        page.context.wait_for_event("close", timeout=0)
    except KeyboardInterrupt:
        page.context.close()
    finally:
        page._dashboard_playwright.stop()


if __name__ == "__main__":
    main()
