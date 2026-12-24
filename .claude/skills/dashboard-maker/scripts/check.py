"""Read a draft without changing it and report where to look."""
import argparse
import colorsys
import json
import re
import sys
from pathlib import Path

import drafts
import parts
from htmldoc import Document, DuplicatePart, read

EMOJI = re.compile(r"[\U0001f000-\U0001faff\u2600-\u27bf]\ufe0f?|\ufe0f|\u20e3")
RULE = re.compile(r"([^{}]+)\{([^{}]+)\}")
GRID = re.compile(r"^(?:padding|margin|gap|row-gap|column-gap|min-height|height|width|min-width|"
                  r"(?:min-)?(?:block|inline)-size|border-radius|inset)(?:-[\w-]+)?$")
NAMED_COLORS = dict(zip(
    "red green blue purple magenta cyan orange yellow lime pink teal navy tomato gold brown coral rebeccapurple".split(),
    "#ff0000 #008000 #0000ff #800080 #ff00ff #00ffff #ffa500 #ffff00 #00ff00 #ffc0cb #008080 #000080 #ff6347 #ffd700 #a52a2a #ff7f50 #663399".split(),
))
COLOR = re.compile(r"#[\da-f]{3,8}\b|(?:rgb|hsl)a?\([^)]*\)|\b(?:red|green|blue|purple|magenta|cyan|orange|yellow|lime|pink|teal|navy|tomato|gold|brown|coral|rebeccapurple)\b", re.I)
STATUS = r"(?:good|success|warning|warn|error|danger)"
STATUS_CLASS = rf"(?:dm-)?(?:status-|text-|is-|bg-)?{STATUS}(?:-state)?"
SERIES_CLASS = r"(?:(?:dm-|chart-)?series(?:-[\w-]+)?|dm-(?:heat-\d+|fill|line|area|dot|band|ring))"
OTHER_TOKENS = {f"--dm-{role}" for role in (*drafts.ROLES, "neutral", "neutral-deep")} - {"--dm-accent"}
STATUS_TOKEN = rf"--(?:dm-)?(?:status-)?{STATUS}(?:-[\w-]+)?"
COLOR_PROPERTY = re.compile(r"color|background(?:-[\w-]+)?|border(?:-[\w-]+)?|fill|stroke|outline(?:-color)?")
TIME = re.compile(r"\d{1,2}:\d{2}|\d{4}[-.]\d{1,2}|\d+월\s*\d+일")
MESSAGES = {
    "emoji": ("이모지가 있어요", "글자나 같은 모양의 선 아이콘으로 바꿔 주세요."),
    "gradient": ("그라데이션이 있어요", "한 가지 색으로 칠해 주세요."),
    "shadow": ("빛 번짐이나 색 그림자가 있어요", "잔잔한 테두리를 써 주세요."),
    "uppercase": ("대문자 사이가 넓은 글자가 있어요", "보통 문장처럼 적어 주세요."),
    "grid": ("간격이나 크기가 4의 배수가 아니에요", "가까운 4의 배수로 맞춰 주세요."),
    "accent": ("화면에 강조색이 여러 가지예요", "그래프 바깥의 강조색을 하나로 맞춰 주세요."),
    "animation": ("움직임이 반복돼요", "필요한 상태 변화만 한 번 보여 주세요."),
    "keep-all": ("한글 단어가 중간에서 끊길 수 있어요", "단어 단위 줄바꿈을 켜 주세요."),
    "unit": ("값의 단위가 없어요", "숫자 옆이나 기준 줄에 단위를 적어 주세요."),
    "asof": ("기준 시각이 없어요", "언제 잰 값인지 적어 주세요."),
    "source": ("공개 자료 출처가 없어요", "기준 줄에 공개 자료와 출처 이름을 표시해 주세요."),
    "fake": ("가짜 데이터 표시가 없어요", "값의 기준 줄에 ‘가짜 데이터’를 적어 주세요."),
    "mismatch": ("화면에 보이는 값과 저장된 데이터가 달라요", "표시값과 저장 데이터 중 기준을 맞춰 주세요."),
    "stale": ("값이 바뀌었는데 비교 문구는 예전 그대로예요", "비교 문구를 고치거나 지우고, 그대로 맞다면 그대로 두기를 골라 주세요."),
    "shared": ("같은 자료를 쓰는 부품끼리 값이 달라요", "맞는 값을 확인해 두 부품을 같게 고쳐 주세요."),
    "derived": ("원본 표로 계산한 값과 달라요", "원본 표를 고치거나 이 부품을 따로 쓰도록 정해 주세요."),
    "detached": ("원본 표와 연결을 끊은 값이에요", "표를 고쳐도 이 부품은 바뀌지 않아요."),
    "mixed-sample": ("공개 자료와 가짜 예시 데이터가 함께 들어 있어요", "예시 데이터 부품을 실제 데이터에 연결하거나 빼 주세요."),
    "duplicate": ("부품 번호가 겹쳐요", "부품마다 다른 번호를 넣어 주세요."),
    "contract": ("부품 표시나 데이터 형식이 맞지 않아요", "부품 이름과 번호, 모양, 자리, 데이터를 확인해 주세요."),
    "external": ("다른 주소의 자료를 불러와요", "시안 안에 자료를 넣어 주세요."),
    "warning": ("이 모양에는 주의할 점이 있어요", "간단한 모양으로 바꾸거나 그대로 둘지 골라 주세요."),
    "overflow": ("화면이 가로로 넘쳐요", "폭을 줄이거나 줄을 나눠 주세요."),
    "clip": ("글자가 잘려요", "공간을 넓히거나 여러 줄로 보여 주세요."),
    "overlap": ("글자가 서로 겹쳐요", "글자 사이의 공간을 넓혀 주세요."),
    "contrast": ("글자와 바탕의 밝기 차이가 작아요", "글자와 바탕의 밝기 차이를 키워 주세요."),
    "touch": ("누르는 곳이 24픽셀보다 작아요", "손이 닿는 영역을 키워 주세요."),
}


def finding(rule, node=None, *, hint="", detail="", warning=False):
    direct = node is not None and node.attrs.get("data-user-choice") == "true"
    name = node.name if node is not None else "시안 전체"
    slot = node.attrs.get("data-slot", "화면 전체") if node is not None else "화면 전체"
    problem, fix = MESSAGES[rule]
    status = "확인해 보세요" if direct or warning else "고쳐야 함"
    return {"rule": rule, "level": status, "part": name, "slot": slot,
            "part_id": node.id if node is not None else None,
            "message": f"{status} · {name} ({slot}{hint}) · "
                       + ("직접 고른 부품 · " if direct else "") + f"{problem}. {detail or fix}"}


def owner(node):
    while node is not None and not node.id:
        node = node.parent
    return node


def colors(value):
    for match in COLOR.finditer(value):
        raw = match[0].lower()
        if raw.startswith("#"):
            raw = raw[1:]
            if len(raw) in (3, 4):
                raw = "".join(x * 2 for x in raw)
            if len(raw) >= 6:
                rgb = tuple(int(raw[k:k+2], 16) for k in (0, 2, 4))
                if max(rgb) - min(rgb) > 24:
                    yield "#" + raw[:6]
        elif raw.startswith(("rgb", "hsl")):
            channels = re.findall(r"[+-]?(?:\d*\.\d+|\d+)(?:%|deg|grad|rad|turn)?", raw)[:3]
            if len(channels) != 3:
                continue
            if raw.startswith("rgb"):
                rgb = tuple(round(float(x[:-1]) * 255 / 100) if x.endswith("%") else round(float(x))
                            for x in channels)
            else:
                hue, saturation, lightness = channels
                angle = re.fullmatch(r"([+\d.-]+)(.*)", hue)
                turn = {"": 360, "deg": 360, "grad": 400, "rad": 6.283185307179586, "turn": 1}
                if not angle or not saturation.endswith("%") or not lightness.endswith("%"):
                    continue
                h = (float(angle[1]) / turn[angle[2]]) % 1
                rgb = tuple(round(x * 255) for x in colorsys.hls_to_rgb(
                    h, float(lightness[:-1]) / 100, float(saturation[:-1]) / 100))
            rgb = tuple(max(0, min(255, x)) for x in rgb)
            if max(rgb) - min(rgb) > 24:
                yield "#" + "".join(f"{x:02x}" for x in rgb)
        else:
            yield NAMED_COLORS.get(raw, raw)


def accent_colors(properties):
    for key, value in properties:
        if key in OTHER_TOKENS or re.fullmatch(STATUS_TOKEN, key):
            continue
        if key.startswith("--") or COLOR_PROPERTY.fullmatch(key):
            value = re.sub(rf"var\(\s*{STATUS_TOKEN}\s*(?:,[^()]*(?:\([^()]*\)[^()]*)*)?\)", "", value)
            value = re.sub(r"url\([^)]*\)|--[\w-]+", "", value)
            yield from colors(value)


def special_color_node(node):
    while node is not None:
        classes = (node.attrs.get("class") or "").split()
        if (any(re.fullmatch(rf"{STATUS_CLASS}|{SERIES_CLASS}", c) for c in classes)
                or re.fullmatch(STATUS, (node.attrs.get("data-status") or ""))):
            return True
        node = node.parent
    return False


def special_color_selector(selector):
    return bool(re.search(rf"\.(?:{STATUS_CLASS}|{SERIES_CLASS})(?![\w-])"
                          rf"|\[data-status\s*=\s*['\"]?{STATUS}['\"]?\s*\]", selector))

def declarations(css):
    return [(key.strip().lower(), value.strip().lower()) for rule in css.split(";")
            for key, sep, value in [rule.partition(":")] if sep]


def style_checks(css):
    for key, value in declarations(css):
        if key == "word-break" and value.split("!")[0].strip() in {"normal", "break-all", "break-word"}:
            yield "keep-all"
        if "gradient(" in value:
            yield "gradient"
        if ("shadow" in key or "drop-shadow(" in value) and value != "none":
            if list(colors(value)) or key == "text-shadow" or "drop-shadow(" in value:
                yield "shadow"
            elif re.match(r"^(?:0(?:px)?\s+){2}[1-9]", value):
                yield "shadow"
        if "animation" in key and re.search(r"\b(?:infinite|pulse|shimmer|ping)\b", value):
            yield "animation"
        if GRID.fullmatch(key) and any(float(n) % 4 for n in re.findall(r"(?<![\w.])(-?\d+(?:\.\d+)?)px", value)):
            yield "grid"


def tracked(value, label=""):
    props = dict(declarations(value))
    return (bool(re.match(r"(?:\+?0?\.\d+|[1-9]\d*(?:\.\d+)?)(?:px|em|rem)", props.get("letter-spacing", "")))
            and (props.get("text-transform") == "uppercase" or re.fullmatch(r"[A-Z][A-Z0-9 &-]{2,}", label.strip())))


def visible_text(source):
    return "".join(parts.FieldText(source).fragments)



def field_text(doc, field, part):
    def hidden(node):
        style = dict(declarations(node.attrs.get("style") or ""))
        return ("hidden" in node.attrs or node.tag in {"script", "style", "template", "noscript"}
                or any(style.get(key, "").split("!")[0].strip() in values for key, values in
                       (("display", {"none"}), ("visibility", {"hidden", "collapse"}), ("opacity", {"0"}))))

    def collect(node):
        if hidden(node) or node.id and node is not part:
            return ""
        starts = [node.body, *(child.end for child in node.children)]
        ends = [*(child.start for child in node.children), node.close]
        return "".join(visible_text(doc.source[a:b]) + (collect(node.children[i]) if i < len(node.children) else "")
                       for i, (a, b) in enumerate(zip(starts, ends)))

    ancestor = field
    while ancestor is not None:
        if hidden(ancestor):
            return ""
        ancestor = ancestor.parent
    return collect(field).strip() if field is not None else ""


def label_checks(unit, fields, source=None, given=False):
    asof = " ".join(fields.get("asof", "").split())
    if unit != "단위 없음" and (not unit or not (
            fields["unit"].strip() if "unit" in fields else re.search(r"(?:^|[·\s])단위\s*:?\s*([^·\s:]+)", asof))):
        yield "unit"
    if not TIME.search(asof) and not (source and re.search(r"\d{4}년", asof)):
        yield "asof"
    if isinstance(source, dict) and source.get("url") and source.get("name"):
        if "공개 자료" not in asof or str(source["name"]) not in asof:
            yield "source"
    elif given:
        if not re.search(r"받은\s+자료", asof):
            yield "fake"
    elif not re.search(r"가짜\s+데이터", asof):
        yield "fake"

def selector_match(node, selector):
    # Static simple selectors cover the labels and local rules authored by the builder.
    selector = selector.strip()
    match = re.fullmatch(r"([a-z][\w-]*)?((?:[.#][\w-]+)*)(?:\[data-part-id=['\"]?([\w-]+)['\"]?\])?", selector)
    if not match or not selector:
        return False
    tag, modifiers, part_id = match.groups()
    return ((not tag or node.tag == tag) and (not part_id or node.id == part_id)
            and all(name in (node.attrs.get("class") or "").split() if mode == "." else node.attrs.get("id") == name
                    for mode, name in re.findall(r"([.#])([\w-]+)", modifiers)))


def static(source):
    import inventory
    import tables
    found = []
    has_public = False
    sample_nodes = []
    shared = {}
    try:
        doc = Document(source)
    except DuplicatePart as error:
        return [finding("duplicate", detail=f"번호 ‘{error.part_id}’를 확인해 주세요.")]
    except ValueError as error:
        return [finding("contract", detail=str(error))]
    add = lambda rule, node=None, **kw: found.append(finding(rule, owner(node), **kw))
    library = parts.catalog()
    sheets = [doc.source[n.body:n.close] for n in doc.nodes if n.tag == "style"]
    css = re.sub(r"/\*.*?\*/", "", "\n".join(sheets), flags=re.S)
    rules = RULE.findall(css)
    styles = [n.attrs.get("style") or "" for n in doc.nodes]
    if not re.search(r"\bword-break\s*:\s*keep-all\b", css + ";".join(styles), re.I):
        add("keep-all")
    accent_uses = []
    canonical = set()
    for selector, values in rules:
        selector = re.sub(r"^\s*@[^{}]*?(?=[:.#\[])", "", selector).strip()
        matches = [n for n in doc.nodes if any(selector_match(n, s) for s in selector.split(","))]
        owners = {owner(n) for n in matches} or {None}
        for rule in set(style_checks(values)):
            for node in owners:
                add(rule, node)
        if matches:
            for node in matches:
                if tracked(values, visible_text(doc.source[node.body:node.close])):
                    add("uppercase", node)
        elif tracked(values):
            add("uppercase")
        properties = declarations(values)
        for key, value in properties:
            if key == "--dm-accent" and selector in {":root", "html"}:
                selected = set(colors(value))
                if len(selected) > (2 if "light-dark(" in value else 1):
                    add("accent")
                canonical.update(selected)
        for item in selector.split(","):
            if special_color_selector(item):
                continue
            matched = [node for node in matches if selector_match(node, item)]
            locations = {owner(node) for node in matched if not special_color_node(node)}
            if not matched:
                locations = {None}
            local = set(accent_colors([(k, v) for k, v in properties
                                       if k != "--dm-accent" or selector not in {":root", "html"}]))
            if local:
                accent_uses.extend((node, local) for node in locations)
    if len(canonical) > 4:
        add("accent")
    external_css = re.compile(r"@import\b|url\(\s*['\"]?(?!data:|#)[^)'\"\s]+", re.I)
    if external_css.search(css):
        add("external")
    for node, style in zip(doc.nodes, styles):
        attrs = node.attrs
        if not special_color_node(node):
            local = set(accent_colors([*declarations(style),
                                       *((key, attrs[key] or "") for key in ("fill", "stroke", "color") if key in attrs)]))
            if local:
                accent_uses.append((node, local))
        for rule in set(style_checks(style)):
            add(rule, node)
        if tracked(style, visible_text(doc.source[node.body:node.close])):
            add("uppercase", node)
        if (external_css.search(style)
                or any(attrs.get(key, "").strip() and not attrs[key].strip().startswith(("#", "data:"))
                       for key in ("src", "srcset", "poster", "action", "formaction", "ping", "background", "data")
                       if attrs.get(key) is not None)
                or any(attrs.get(k) and not attrs[k].startswith(("#", "data:"))
                       for k in ("href", "xlink:href"))
                or node.tag == "base"
                or node.tag == "meta" and (attrs.get("http-equiv") or "").lower() == "refresh"):
            add("external", node)
        if node.tag == "script" and attrs.get("type") != "application/json":
            if re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|import)\b", doc.source[node.body:node.close]):
                add("external", node)
        if node.tag not in {"script", "style"}:
            starts = [node.body, *(child.end for child in node.children)]
            ends = [*(child.start for child in node.children), node.close]
            if any(EMOJI.search(visible_text(source[a:b]))
                   for a, b in zip(starts, ends)):
                add("emoji", node)
        if not (node.id or "data-part" in attrs or "data-part-id" in attrs):
            continue
        definition = library.get(attrs.get("data-part"))
        variant = next((v for v in definition["variants"] if v["id"] == attrs.get("data-variant")), None) if definition else None
        if not variant or not all((attrs.get("data-" + k) or "").strip() for k in ("part-id", "name", "slot")):
            add("contract", node)
            continue
        if variant.get("warn"):
            warn = variant["warn"]
            kind, slash, alternative = warn["instead"].rpartition("/")
            alt = library[kind] if slash else definition
            name = next((v["name"] for v in alt["variants"] if v["id"] == alternative), alternative)
            add("warning", node, detail=f"{warn['why']} 대안은 ‘{name}’이에요.")
        try:
            full_fields, values = parts.data(doc, node)
            if parts.incompatibility(definition, definition, values):
                add("contract", node)
        except (ValueError, TypeError, AttributeError):
            add("contract", node)
            continue
        if isinstance(values, dict) and values.get("control") is not None:
            try:
                tables.validate_control(tables.load(doc), attrs["data-part"], attrs["data-variant"], values["control"])
            except ValueError as err:
                add("contract", node, detail=str(err))
        if definition["shape"] != "none":
            fields = {name: field_text(doc, item, node)
                      for name, item in doc.own_fields(node).items() if name in {"unit", "asof"}}
            is_given = bool(values.get("given") and not values.get("fake"))
            if isinstance(values.get("source"), dict) and values.get("given"):
                add("contract", node, detail="공개 자료 출처(source)와 받은 자료(given)는 함께 쓸 수 없어요.")
            for rule in label_checks(str(values.get("unit") or "").strip(), fields, values.get("source"), given=is_given):
                if rule == "fake" and is_given:
                    add(rule, node, detail="값의 기준 줄에 ‘받은 자료’를 적어 주세요.")
                else:
                    add(rule, node)
            mm = inventory.display_mismatch(definition, full_fields, values)
            if mm:
                add("mismatch", node,
                    detail=f"표시 {mm['shown_value']}{mm['shown_unit']} ≠ 저장 {mm['stored_value']}{mm['stored_unit']}. 둘 중 맞는 기준으로 맞춰 주세요.")
            if values.get("delta_basis") and field_text(doc, doc.own_fields(node).get("delta"), node):
                add("stale", node)
            if values.get("detached"):
                add("detached", node, warning=True)
            if values.get("item"):
                key = values["item"], full_fields.get("title")
                numbers = parts.payload(definition["shape"], values)
                first, expected = shared.setdefault(key, (node, numbers))
                if numbers != expected:
                    add("shared", node, detail=f"‘{first.name}’({first.attrs['data-slot']})과 비교해 맞는 값으로 고쳐 주세요.")
            if (isinstance(values.get("source"), dict) or is_given) and not values.get("fake"):
                has_public = True
            if bool(values.get("fake") or "가짜 데이터" in fields.get("asof", "")):
                sample_nodes.append(node)
    try:
        for node in tables.issues(doc):
            add("derived", node)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as error:
        add("contract", detail=str(error) if isinstance(error, ValueError) else "시안의 원본 표를 읽을 수 없어요.")
    if has_public and sample_nodes:
        for snode in sample_nodes:
            add("mixed-sample", snode, warning=True)
    all_accents = canonical.union(*(used for _, used in accent_uses))
    if len(all_accents) > (len(canonical) or 1):
        for node, used in accent_uses:
            if used - canonical:
                add("accent", node)
    root = next((node for node in doc.nodes if node.tag == "html"), None)
    if not doc.parts or root is None or root.attrs.get("lang") != "ko" or not any(
            node.tag == "style" and node.attrs.get("id") == "dm-parts-css" for node in doc.nodes):
        add("contract")
    return list({item["message"]: item for item in found}.values())


def luminance(rgb):
    def channel(n):
        value = n / 255
        return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
    return sum(k * channel(n) for k, n in zip((.2126, .7152, .0722), rgb))


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


def render_checks(source):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return [], "브라우저로 보는 검사를 건너뛰었어요. 화면 검사 도구가 설치되어 있지 않아요."
    doc = Document(source)
    library = parts.catalog()
    units = {}
    for key, node in doc.parts.items():
        definition = library.get(node.attrs.get("data-part"))
        if definition and definition["shape"] != "none":
            try:
                _, values = parts.data(doc, node)
                units[key] = str(values.get("unit") or "").strip(), values.get("source"), bool(values.get("given") and not values.get("fake"))
            except (ValueError, TypeError, AttributeError):
                continue
    output = {}
    try:
        with sync_playwright() as browser_api:
            browser = browser_api.chromium.launch()
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())
            js = read(Path(__file__).with_name("render_checks.js"))
            # Run measurements while preventing executable draft code and resource loading.
            protected = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                         'style-src \'unsafe-inline\'; img-src data:">'
                         )
            safe = re.sub(r"(<head\b[^>]*>)", lambda m: m[0] + protected, source, count=1, flags=re.I)
            if safe == source:
                safe = protected + source
            for width in (1360, 390):
                page.set_viewport_size({"width": width, "height": 900})
                for theme, label in (("light", "밝게"), ("dark", "어둡게")):
                    page.emulate_media(color_scheme=theme, reduced_motion="reduce")
                    page.set_content(safe, wait_until="domcontentloaded", timeout=5000)
                    rendered, labels = page.evaluate(js)
                    for part_id, (unit, origin, is_given) in units.items():
                        rendered.extend((rule, part_id) for rule in label_checks(unit, labels.get(part_id, {}), origin, given=is_given))
                    for rule, part_id in rendered:
                        key = (rule, part_id)
                        output.setdefault(key, []).append(f"{width}px {label}")
            browser.close()
    except Error as error:
        reason = str(error).splitlines()[0]
        return [], f"브라우저로 보는 검사를 건너뛰었어요. 브라우저 검사 오류가 있었어요. {reason}"
    result = [finding(rule, doc.parts.get(part_id), hint=" · " + ", ".join(views))
              for (rule, part_id), views in output.items()]
    return result, ""


def inspect(path, source=None):
    source = read(path) if source is None else source
    findings = static(source)
    try:
        rendered, skipped = render_checks(source)
    except ValueError:
        rendered, skipped = [], "부품 구조부터 고쳐야 브라우저로 볼 수 있어요."
    static_labels = {(item["rule"], item["part"], item["slot"]) for item in findings
                     if item["rule"] in {"unit", "asof", "fake", "source"}}
    return findings + [item for item in rendered
                       if (item["rule"], item["part"], item["slot"]) not in static_labels], skipped


def report(findings, skipped, *, as_json=False):
    if as_json:
        print(json.dumps({"findings": findings, "rendered_skipped": skipped or None}, ensure_ascii=False, indent=2))
    else:
        for item in findings:
            print(item["message"])
        if skipped:
            print(skipped)
        if not findings:
            print("고쳐야 할 점이나 확인할 점을 찾지 못했어요.")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="시안의 글자, 색, 배치와 데이터 표시 검사")
    parser.add_argument("draft", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        findings, skipped = inspect(args.draft)
    except (OSError, ValueError) as error:
        print(f"시안을 읽지 못했어요. {error}", file=sys.stderr)
        return 1
    report(findings, skipped, as_json=args.json)
    return int(any(item["level"] == "고쳐야 함" for item in findings))


if __name__ == "__main__":
    sys.exit(main())

