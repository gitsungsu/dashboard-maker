
import difflib
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from html import escape
from html.parser import HTMLParser
from pathlib import Path

VOID = set("area base br col embed hr img input link meta param source track wbr".split())
ATTR = re.compile(r"""(\s+)([^\s=/>]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?""")


def read(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return stream.read()


LINE_ENDING = re.compile(r"\r\n?|\n")
BOM = "\ufeff"


def align_saved_text(before, after):
    """Undo a file-wide editor format change before the strict scope check."""
    previous = before.removeprefix(BOM)
    current = after.removeprefix(BOM)
    old_endings = LINE_ENDING.findall(previous)
    new_endings = LINE_ENDING.findall(current)
    styles = set(old_endings)
    if len(set(new_endings)) == 1 and styles != set(new_endings) and styles:
        if len(styles) == 1:
            current = LINE_ENDING.sub(lambda _: old_endings[0], current)
        else:
            old_lines = LINE_ENDING.split(previous)
            new_lines = LINE_ENDING.split(current)
            alignment = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
            for op, a, b, c, d in alignment.get_opcodes():
                if op == "equal" or (op == "replace" and b - a == d - c):
                    for i, j in zip(range(a, b), range(c, d)):
                        if i < len(old_endings) and j < len(new_endings):
                            new_endings[j] = old_endings[i]
            current = "".join(line + ending for line, ending in zip(new_lines, [*new_endings, ""]))
    return (BOM if before.startswith(BOM) else "") + current


def atomic(path, text, *, verify=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False,
                                     encoding="utf-8", newline="") as stream:
        temp = Path(stream.name)
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        for attempt in range(6):
            try:
                if verify:
                    verify()
                temp.replace(path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.06 * (attempt + 1))
    finally:
        temp.unlink(missing_ok=True)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict
    start: int
    body: int
    close: int
    end: int
    parent: object
    children: list = field(default_factory=list)

    @property
    def id(self):
        return self.attrs.get("data-part-id")

    @property
    def name(self):
        return self.attrs.get("data-name", self.id)


class DuplicatePart(ValueError):
    def __init__(self, part_id):
        self.part_id = part_id
        super().__init__(f"부품 번호가 겹쳐요. {part_id}")


class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer("\n", source)]
        self.stack = []
        self.nodes = []
        self.parts = {}
        self.feed(source)
        self.close()
        if any(node.id for node in self.stack):
            raise ValueError("닫는 태그가 없는 부품이 있어요.")

    def source_offset(self):
        row, col = self.getpos()
        return self.lines[row - 1] + col

    def start(self, tag, attrs, closed):
        start = self.source_offset()
        body = start + len(self.get_starttag_text())
        parent = self.stack[-1] if self.stack else None
        node = Node(tag, dict(attrs), start, body, body, body, parent)
        if parent:
            parent.children.append(node)
        self.nodes.append(node)
        if node.id:
            if node.id in self.parts:
                raise DuplicatePart(node.id)
            self.parts[node.id] = node
        if not closed and tag not in VOID:
            self.stack.append(node)

    def handle_starttag(self, tag, attrs):
        self.start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self.start(tag, attrs, True)

    def handle_endtag(self, tag):
        start = self.source_offset()
        for i in range(len(self.stack) - 1, -1, -1):
            node = self.stack[i]
            if node.tag == tag:
                for unclosed in self.stack[i + 1:]:
                    if unclosed.id:
                        raise ValueError(f"닫는 태그가 없는 부품이에요. {unclosed.name}")
                    unclosed.close = unclosed.end = start
                node.close = start
                node.end = self.source.index(">", start) + 1
                del self.stack[i:]
                break

    def descendants(self, node):
        return [part for part in self.parts.values()
                if node.body <= part.start < part.end <= node.close]

    def own_fields(self, node):
        fields = {}
        def visit(item):
            if item.id and item is not node:
                return
            key = item.attrs.get("data-field")
            if key:
                fields[key] = item
            for child in item.children:
                visit(child)
        visit(node)
        return fields

    def fragment(self, node):
        return self.source[node.start:node.end]


class ScopeError(ValueError):
    pass


class IncludeChildren(ValueError):
    def __init__(self, children):
        self.names = [part.name for part in children]
        super().__init__(f"안에 든 부품 {len(self.names)}개도 같이 빠져요: {', '.join(self.names)}")


def splice(source, changes):
    for start, end, replacement in sorted(changes, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def projected(doc, targets, region=None, own=False, anchors=frozenset()):
    start, end = (region.start, region.end) if region else (0, len(doc.source))
    cursor = start
    pieces = []
    markers = []
    for node in doc.parts.values():
        if node is region or not (cursor <= node.start and node.end <= end):
            continue
        if node.id in targets or own:
            pieces.append(doc.source[cursor:node.start])
            if node.id in anchors:
                markers.append(("".join(pieces), node.id))
                pieces.clear()
            cursor = node.end
    pieces.append(doc.source[cursor:end])
    return (tuple(markers), "".join(pieces)) if anchors else "".join(pieces)


def guard(before, after, target_ids, *, relocating=False, intact=()):
    targets = set(target_ids)
    old = Document(before)
    new = Document(after)
    old_ids = [key for key in old.parts if key not in targets]
    new_ids = [key for key in new.parts if key not in targets]
    affected = []
    for key in intact:
        a, b = old.parts.get(key), new.parts.get(key)
        if not a or not b or digest(old.fragment(a)) != digest(new.fragment(b)):
            affected.append((a or b).name if a or b else key)
    for key in dict.fromkeys(old_ids + new_ids):
        a, b = old.parts.get(key), new.parts.get(key)
        if not a or not b or digest(projected(old, targets, a, own=True)) != digest(
                projected(new, targets, b, own=True)):
            affected.append((a or b).name)
    if old_ids != new_ids:
        affected.extend(old.parts[key].name for i, key in enumerate(old_ids)
                        if i >= len(new_ids) or key != new_ids[i])
    anchors = frozenset() if relocating else targets & old.parts.keys() & new.parts.keys()
    if (projected(old, targets, anchors=anchors) != projected(new, targets, anchors=anchors)
            or affected):
        names = ", ".join(dict.fromkeys(affected)) or "부품 사이 또는 문서 바탕"
        raise ScopeError(f"고른 부품 밖이 바뀌어서 적용하지 않았어요. {names}")
    return len(old_ids)



def protected_spans(doc, targets):
    edges = [(pos, entering, node.id) for node in doc.parts.values()
             for pos, entering in ((node.start, True), (node.end, False))]
    active = []
    start = 0
    for end, entering, part_id in sorted(edges):
        if start < end and (not active or active[-1] not in targets):
            yield start, end
        if entering:
            active.append(part_id)
        else:
            active.pop()
        start = end
    yield start, len(doc.source)


def align_draft_saved_text(before, after, targets):
    aligned = align_saved_text(before, after)
    if len(set(LINE_ENDING.findall(before))) <= 1 or len(set(LINE_ENDING.findall(after))) != 1:
        return aligned

    def protected(source):
        spans = list(protected_spans(Document(source), targets))
        text = "".join(source[start:end] for start, end in spans)
        return LINE_ENDING.sub("\n", text), [match for start, end in spans
                                             for match in LINE_ENDING.finditer(source, start, end)]

    # Part boundaries disambiguate changed lines that contain protected HTML.
    old_text, old_endings = protected(before)
    new_text, new_endings = protected(aligned)
    if old_text != new_text:
        return aligned
    return splice(aligned, [(new.start(), new.end(), old[0])
                            for old, new in zip(old_endings, new_endings) if old[0] != new[0]])


def with_attrs(tag, updates):
    start = re.match(r"<[^\s/>]+", tag).end()
    changes = []
    for match in ATTR.finditer(tag, start):
        key = match[2].lower()
        if key in updates:
            changes.append((match.start(), match.end(),
                            f' {key}="{escape(str(updates[key]), quote=True)}"'))
            updates = {k: v for k, v in updates.items() if k != key}
    end = len(tag) - (2 if tag.endswith("/>") else 1)
    if updates:
        changes.append((end, end, "".join(f' {key}="{escape(str(value), quote=True)}"'
                                         for key, value in updates.items())))
    return splice(tag, changes)


STYLE_RULES = {
    "grid-column": r"span [1-9][0-9]?",
    "grid-row": r"span [1-9][0-9]?",
    "min-height": r"[0-9]{1,4}px",
    "color": r"#[0-9a-fA-F]{6}",
    "background": r"#[0-9a-fA-F]{6}",
    "--dm-accent": r"#[0-9a-fA-F]{6}",
    "font-size": r"(?:[8-9]|[1-9][0-9])px",
}


def data_fragment(doc, node, new_values, extra_fields, *, mark_modified=True, track_provenance=None):
    """Redraw one part with new data, keeping its style, wording, provenance, and nested parts."""
    import parts
    if track_provenance is None:
        track_provenance = mark_modified
    source = doc.source
    newline = "\r\n" if "\r\n" in source and source.count("\r\n") == source.count("\n") else "\n"
    fields, old_values = parts.data(doc, node)
    meta = parts.definition(node.attrs["data-part"])
    variant = node.attrs["data-variant"]
    data_changed = (parts.payload(meta["shape"], new_values) + str(new_values.get("asof"))
                    != parts.payload(meta["shape"], old_values) + str(old_values.get("asof")))
    new_fields = dict(fields)
    for f_key, f_val in extra_fields.items():
        if isinstance(f_key, str) and isinstance(f_val, str):
            new_fields[f_key] = f_val
    if meta["shape"] == "single":
        scalar_val = parts.readings.scalar(new_values)
        if "value" not in extra_fields:
            new_fields["value"] = parts.charts.fmt(scalar_val)
        if "unit" in new_values and "unit" not in extra_fields:
            new_fields["unit"] = str(new_values.get("unit") or "")
    if mark_modified:
        if new_fields.get("delta", "").strip() and "delta" not in extra_fields:
            def goal(vals):
                return f"목표 {vals['target']}{vals.get('unit') or ''}" if vals.get("target") is not None else ""
            if fields["delta"] == goal(old_values):
                new_fields["delta"] = goal(new_values)
            else:
                basis = old_values.get("delta_basis") or parts.comparison_basis(old_values)
                new_values.pop("delta_basis", None)
                if parts.comparison_basis(new_values) != basis:
                    new_values["delta_basis"] = basis
        elif "delta" in extra_fields:
            new_values.pop("delta_basis", None)
    old_unit = str(old_values.get("unit") or "")
    new_unit = str(new_values.get("unit") or "")
    if "asof" in new_fields and old_unit and new_unit and old_unit != new_unit:
        new_fields["asof"] = new_fields["asof"].replace(f"단위 {old_unit}", f"단위 {new_unit}")
    old_asof = str(old_values.get("asof") or "")
    new_asof = str(new_values.get("asof") or "")
    if "asof" in new_fields and old_asof and new_asof and old_asof != new_asof:
        new_fields["asof"] = new_fields["asof"].replace(old_asof, new_asof)
    if "asof" in new_fields and old_values.get("user_modified") and not new_values.get("user_modified") and not track_provenance:
        if "공개 자료 기반 · 사용자 수정 · " in new_fields["asof"]:
            new_fields["asof"] = new_fields["asof"].replace("공개 자료 기반 · 사용자 수정 · ", "공개 자료 · ", 1)
        elif "공개 자료 기반 · 사용자 수정" in new_fields["asof"]:
            new_fields["asof"] = new_fields["asof"].replace("공개 자료 기반 · 사용자 수정", "공개 자료", 1)
    if "asof" in new_fields and new_values.get("given") and not new_values.get("fake"):
        if "가짜 데이터" in new_fields["asof"]:
            new_fields["asof"] = new_fields["asof"].replace("가짜 데이터", "받은 자료", 1)
    if track_provenance and data_changed and not old_values.get("fake") and isinstance(old_values.get("source"), dict):
        new_values["source"] = old_values["source"]
        new_values["fake"] = False
        new_values["user_modified"] = True
        asof_text = new_fields.get("asof", "")
        if "공개 자료 기반 · 사용자 수정" not in asof_text:
            if "공개 자료 · " in asof_text:
                new_fields["asof"] = asof_text.replace("공개 자료 · ", "공개 자료 기반 · 사용자 수정 · ", 1)
            elif "공개 자료" in asof_text:
                new_fields["asof"] = asof_text.replace("공개 자료", "공개 자료 기반 · 사용자 수정", 1)
            else:
                src_name = str(old_values["source"].get("name") or "")
                prefix = f"공개 자료 기반 · 사용자 수정 · {src_name}" if src_name else "공개 자료 기반 · 사용자 수정"
                new_fields["asof"] = f"{prefix} · {asof_text}".strip(" ·")
    children = doc.descendants(node)
    fragment = parts.render(
        meta["kind"], variant, part_id=node.id, name=node.name,
        slot=node.attrs["data-slot"], style=node.attrs.get("style", ""),
        fields=new_fields, values=new_values
    ).replace("\n", newline)
    if node.attrs.get("data-user-choice") == "true":
        root = Document(fragment).parts[node.id]
        fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
    if children:
        outer = [part for part in children if not any(
            other.start < part.start < other.end for other in children)]
        rendered = Document(fragment).parts[node.id]
        if rendered.end == rendered.body:
            raise ValueError("이 모양에는 안에 든 부품을 그대로 둘 수 없어요.")
        fragment = splice(fragment, [(rendered.close, rendered.close,
                                      "".join(map(doc.fragment, outer)))])
    return fragment


def edit(source, operation, target, **args):
    import parts
    doc = Document(source)
    node = doc.parts[target]
    newline = "\r\n" if "\r\n" in source and source.count("\r\n") == source.count("\n") else "\n"
    ids = {target}
    selected = target
    chosen = doc.fragment(node)
    changes = []
    if operation == "set_field":
        item = doc.own_fields(node)[args["field"]]
        if any(part.start >= item.body and part.end <= item.close for part in doc.parts.values()):
            raise ValueError("이 글자 안에 다른 부품이 있어요.")
        changes = [(item.body, item.close, escape(str(args["value"]), quote=False))]
        if args["field"] == "delta":
            values = json.loads(node.attrs.get("data-values", "{}"))
            if values.pop("delta_basis", None):
                changes.append((node.start, node.body, with_attrs(
                    source[node.start:node.body], {"data-values": parts.json_attr(values)})))
    elif operation == "set_style":
        prop, value = args["property"], args["value"]
        if prop not in STYLE_RULES or (value and not re.fullmatch(STYLE_RULES[prop], value)):
            raise ValueError("쓸 수 없는 크기나 색이에요.")
        if prop == "grid-column" and value and node.parent is not None:
            columns = node.parent.attrs.get("data-columns", "")
            if columns.isdecimal() and int(value.split()[1]) > int(columns):
                raise ValueError(f"이 화면은 가로 {columns}칸까지 쓸 수 있어요.")
        rules = [rule for rule in node.attrs.get("style", "").split(";")
                 if rule.strip() and rule.partition(":")[0].strip().lower() != prop]
        if value:
            rules.append(f"{prop}: {value}")
        changes = [(node.start, node.body, with_attrs(source[node.start:node.body],
                                                     {"style": "; ".join(rules)}))]
    elif operation == "set_data":
        import inventory
        raw_values = args.get("values")
        if not isinstance(raw_values, dict):
            raise ValueError("데이터 형식이 올바르지 않아요.")
        fields, old_values = parts.data(doc, node)
        meta = parts.catalog()[node.attrs["data-part"]]
        new_values = dict(raw_values)
        for keep_key in ("item", "label", "shape", "fake", "given", "source", "limits", "user_modified", "delta_basis",
                         "excluded", "detached"):
            if keep_key in old_values and keep_key not in new_values:
                new_values[keep_key] = old_values[keep_key]
        issue = parts.incompatibility(meta, meta, new_values)
        if issue:
            raise ValueError(issue)
        def _norm_payload(vals):
            return parts.payload(meta["shape"], vals) + str(vals.get("asof"))
        has_mismatch = bool(inventory.display_mismatch(meta, fields, old_values))
        extra_fields = args.get("fields") or {}
        if not args.get("force") and not has_mismatch and not extra_fields and _norm_payload(new_values) == _norm_payload(old_values):
            return source, {"count": len(doc.parts) - 1, "name": node.name, "selected": target}
        fragment = data_fragment(doc, node, new_values, extra_fields)
        changes = [(node.start, node.end, fragment)]
    elif operation == "swap":
        children = doc.descendants(node)
        kind = args.get("kind")
        fragment = (parts.swap(doc, node, args["variant"], kind) if kind is not None else
                    parts.swap(doc, node, args["variant"])).replace("\n", newline)
        same = args["variant"] == node.attrs["data-variant"] and kind in (None, node.attrs["data-part"])
        if args.get("override") is True or same and node.attrs.get("data-user-choice") == "true":
            root = Document(fragment).parts[target]
            fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
        if children:
            outer = [part for part in children if not any(
                other.start < part.start < other.end for other in children)]
            rendered = Document(fragment).parts[target]
            if rendered.end == rendered.body:
                raise ValueError("이 모양에는 안에 든 부품을 그대로 둘 수 없어요.")
            fragment = splice(fragment, [(rendered.close, rendered.close,
                                          "".join(map(doc.fragment, outer)))])
        changes = [(node.start, node.end, fragment)]
    elif operation == "remove":
        children = doc.descendants(node)
        if children and args.get("include_children") is not True:
            raise IncludeChildren(children)
        ids.update(part.id for part in children)
        changes = [(node.start, node.end, "")]
        selected = None
    elif operation == "move":
        other = doc.parts[args["other"]]
        where = args["where"]
        if other is node or other.parent is not node.parent or where not in {"before", "after", "swap"}:
            raise ValueError("같은 줄이나 묶음 안에서만 옮길 수 있어요.")
        if where == "swap":
            ids.add(other.id)
            changes = [(node.start, node.end, doc.fragment(other)), (other.start, other.end, chosen)]
        else:
            at = other.start if where == "before" else other.end
            changes = [(node.start, node.end, ""), (at, at, chosen)]
    elif operation in {"add", "duplicate"}:
        selected = "p-" + uuid.uuid4().hex[:12]
        ids = {selected}
        if operation == "add":
            kind, variant = args["kind"], args["variant"]
            meta = parts.catalog()[kind]
            data_from = args.get("data_from")
            if data_from:
                if data_from not in doc.parts:
                    raise ValueError("연결할 원본 데이터를 찾을 수 없어요.")
                src_node = doc.parts[data_from]
                src_meta = parts.catalog()[src_node.attrs["data-part"]]
                src_fields, src_values = parts.data(doc, src_node)
                issue = parts.incompatibility(src_meta, meta, src_values)
                if issue:
                    raise ValueError(issue)
                values = json.loads(json.dumps(src_values, ensure_ascii=False))
                title = str(args.get("title") or src_fields.get("title") or values.get("label") or meta["name"])
                fields = {"title": title}
                if src_fields.get("asof"):
                    fields["asof"] = src_fields["asof"]
                elif values:
                    if values.get("source") and not values.get("fake"):
                        prefix = "공개 자료 기반 · 사용자 수정" if values.get("user_modified") else "공개 자료"
                        origin = f"{prefix} · {values['source'].get('name', '')}".strip(" ·")
                    elif values.get("given") and not values.get("fake"):
                        origin = "받은 자료"
                    else:
                        origin = "가짜 데이터"
                    fields["asof"] = f"{origin} · 단위 {values.get('unit') or '항목'} · 기준 {values.get('asof') or ''}".strip(" ·")
                part_name = f"{meta['name']} · {title}"
            else:
                values = parts.example(meta)
                fields = {}
                part_name = meta["name"]
                if values and any(item.attrs.get("id") == "dm-project" for item in doc.nodes):
                    from datetime import datetime
                    values.update(unit=values.get("unit") or "항목", fake=True, shape=meta["shape"],
                                  asof=datetime.now().strftime("%Y-%m-%d %H:%M"))
                    fields["asof"] = f"가짜 데이터 · 단위 {values['unit']} · 기준 {values['asof']}"
            fragment = parts.render(kind, variant, part_id=selected, name=part_name,
                                    slot=node.attrs["data-slot"] + " 옆", fields=fields, values=values)
            if args.get("override") is True:
                root = Document(fragment).parts[selected]
                fragment = with_attrs(fragment[:root.body], {"data-user-choice": "true"}) + fragment[root.body:]
            fragment = fragment.replace("\n", newline)
        else:
            clone = Document(chosen)
            changes_in_clone = []
            for key, item in clone.parts.items():
                new_id = selected if key == target else "p-" + uuid.uuid4().hex[:12]
                ids.add(new_id)
                changes_in_clone.append((item.start, item.body, with_attrs(
                    chosen[item.start:item.body], {"data-part-id": new_id})))
            fragment = splice(chosen, changes_in_clone)
        changes = [(node.end, node.end, fragment)]
    else:
        raise ValueError("이 작업을 할 수 없어요.")
    moving = set(ids) if operation == "move" else set()
    if moving:
        ids.update(part.id for key in moving for part in doc.descendants(doc.parts[key]))
    after = splice(source, changes)
    count = guard(source, after, ids, relocating=bool(moving), intact=moving)
    label = Document(after).parts[selected].name if operation == "add" else node.name
    return after, {"count": count + len(ids - moving) if moving else count,
                   "name": label, "selected": selected}
