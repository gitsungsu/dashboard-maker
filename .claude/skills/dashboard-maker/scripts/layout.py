"""Bounded layout edits for an existing draft. Never accept replacement HTML."""
import json
import re

import drafts
from drafts import position_grid
from htmldoc import Document, guard, splice, with_attrs

FIXED = {"header", "sidebar", "breadcrumb", "tabs", "filter-bar", "search",
         "date-range", "section-title", "banner"}
MOOD_LABELS = {
    "cool": "차분한 청록",
    "warm": "따뜻한 점토",
    "ink": "선명한 잉크",
    "forest": "깊은 포레스트",
    "slate": "정제된 슬레이트",
    "plum": "차분한 자수정",
}
DENSITY_LABELS = {"compact": "촘촘함", "standard": "보통", "airy": "여유로움"}


def _theme_nodes(doc):
    head = next((node for node in doc.nodes if node.tag == "head"), None)
    if not head:
        return None
    script_node = next((node for node in doc.nodes
                        if node.tag == "script"
                        and node.attrs.get("id") == "dm-project"
                        and node.attrs.get("type") == "application/json"), None)
    if not script_node:
        return None
    parts_style_idx = next((i for i, node in enumerate(doc.nodes)
                            if node.tag == "style" and node.attrs.get("id") == "dm-parts-css"), None)
    if parts_style_idx is None:
        return None
    style_node = next((node for node in doc.nodes[parts_style_idx + 1:]
                       if node.tag == "style" and head.body <= node.start < node.end <= head.close), None)
    if not style_node:
        return None
    try:
        meta = json.loads(doc.source[script_node.body:script_node.close])
    except (ValueError, TypeError):
        return None
    design = meta.get("design") if isinstance(meta, dict) else None
    if not isinstance(design, dict):
        return None
    if (design.get("layout") not in drafts.LAYOUTS
            or design.get("mood") not in drafts.MOODS
            or design.get("density") not in drafts.DENSITIES):
        return None
    return meta, script_node, style_node


def theme_info(doc):
    found = _theme_nodes(doc)
    if not found:
        return None
    meta, _, _ = found
    design = meta["design"]
    return {
        "mood": design["mood"],
        "density": design["density"],
        "moods": [{"id": k, "label": MOOD_LABELS[k],
                   "accent": "#" + drafts.MOODS[k][0][5],
                   "accentDark": "#" + drafts.MOODS[k][1][5]} for k in drafts.MOODS],
        "densities": [{"id": k, "label": DENSITY_LABELS[k]} for k in drafts.DENSITIES],
    }


def restyle(doc, mood, density):
    found = _theme_nodes(doc)
    if not found:
        raise ValueError("이 시안은 계획에서 만든 테마 정보가 없어요.")
    if mood not in drafts.MOODS or density not in drafts.DENSITIES:
        raise ValueError("지원하지 않는 분위기나 간격이에요.")
    meta, script_node, style_node = found
    newline = "\r\n" if "\r\n" in doc.source and doc.source.count("\r\n") == doc.source.count("\n") else "\n"
    new_design = {**meta["design"], "mood": mood, "density": density}
    new_meta = {**meta, "design": new_design}
    new_css = drafts.css(new_design).replace("\n", newline)
    result = splice(doc.source, [
        (style_node.body, style_node.close, new_css),
        (script_node.body, script_node.close, drafts.encoded(new_meta)),
    ])
    old_main = next((node for node in doc.nodes if node.tag == "main"), None)
    new_doc = Document(result)
    new_main = next((node for node in new_doc.nodes if node.tag == "main"), None)
    if (not old_main or not new_main
            or doc.source[old_main.start:] != result[new_main.start:]
            or list(new_doc.parts) != list(doc.parts)):
        raise ValueError("테마를 바꾸는 중 본문 내용이 달라져서 적용하지 않았어요.")
    return result, f"{MOOD_LABELS[mood]} · {DENSITY_LABELS[density]}"


def autofix(source):
    import check
    from htmldoc import edit as doc_edit

    current = source
    fixed = []
    seen = set()
    for _ in range(40):
        issues = [f for f in check.static(current) if f.get("part_id") and f["rule"] in {"emoji", "grid", "accent", "contrast"}]
        if not issues:
            break
        progressed = False
        for issue in issues:
            key = (issue["rule"], issue["part_id"])
            if key in seen:
                continue
            doc = Document(current)
            node = doc.parts.get(issue["part_id"])
            if not node:
                seen.add(key)
                continue
            rule = issue["rule"]
            if rule == "emoji":
                own = doc.own_fields(node)
                changed = False
                for fname, fnode in own.items():
                    text = current[fnode.body:fnode.close]
                    cleaned = check.EMOJI.sub("", text).strip()
                    if cleaned != text and cleaned:
                        current, _ = doc_edit(current, "set_field", node.id, field=fname, value=cleaned)
                        changed = True
                        break
                if changed:
                    fixed.append(f"{node.name}: 이모지 제거")
                    progressed = True
                    break
            elif rule == "grid":
                style = node.attrs.get("style", "")
                match = re.search(r"\bmin-height\s*:\s*(\d+)px", style)
                if match:
                    val = int(match[1])
                    if val % 4 != 0:
                        snapped = max(0, round(val / 4) * 4)
                        current, _ = doc_edit(current, "set_style", node.id, property="min-height", value=f"{snapped}px")
                        fixed.append(f"{node.name}: 최소 높이 {val}px → {snapped}px")
                        progressed = True
                        break
            elif rule in {"accent", "contrast"}:
                style = node.attrs.get("style", "")
                for prop in ("--dm-accent", "color", "background"):
                    if re.search(rf"(?:^|;)\s*{re.escape(prop)}\s*:", style, re.I):
                        current, _ = doc_edit(current, "set_style", node.id, property=prop, value="")
                        fixed.append(f"{node.name}: {prop} 기본 토큰으로 복원")
                        progressed = True
                        break
                if progressed:
                    break
            seen.add(key)
        if not progressed:
            break
    return current, len(fixed), fixed


def batch_edit(source, op, ids, **args):
    from htmldoc import edit as doc_edit

    if not isinstance(ids, list) or not ids:
        raise ValueError("편집할 부품을 선택해 주세요.")
    unique_ids = list(dict.fromkeys(str(i) for i in ids))
    doc = Document(source)
    missing = [pid for pid in unique_ids if pid not in doc.parts]
    if missing:
        raise ValueError("선택한 부품 중 일부를 찾을 수 없어요.")
    current = source
    affected_ids = set(unique_ids)
    if op == "set_style":
        prop, value = args.get("property"), args.get("value", "")
        for pid in unique_ids:
            current, _ = doc_edit(current, "set_style", pid, property=prop, value=value)
    elif op == "reset_style":
        for pid in unique_ids:
            for prop in ("color", "background", "--dm-accent", "font-size", "min-height"):
                node = Document(current).parts[pid]
                if re.search(rf"(?:^|;)\s*{re.escape(prop)}\s*:", node.attrs.get("style", ""), re.I):
                    current, _ = doc_edit(current, "set_style", pid, property=prop, value="")
    elif op == "remove":
        include = bool(args.get("include_children", False))
        # Sort deepest/last first so removing a parent doesn't invalidate child ids prematurely
        ordered = sorted(unique_ids, key=lambda pid: doc.parts[pid].start, reverse=True)
        for pid in ordered:
            cur_doc = Document(current)
            if pid not in cur_doc.parts:
                continue
            children = cur_doc.descendants(cur_doc.parts[pid])
            affected_ids.update(child.id for child in children)
            current, _ = doc_edit(current, "remove", pid, include_children=include)
    else:
        raise ValueError("지원하지 않는 다중 편집 작업이에요.")
    guard(source, current, affected_ids)
    return current, {"name": f"{len(unique_ids)}개 부품", "count": len(unique_ids),
                     "selected": None if op == "remove" else unique_ids[0]}


def span(node, axis):
    match = re.search(rf"\bgrid-{axis}\s*:\s*span\s+(\d+)", node.attrs.get("style", ""))
    return int(match[1]) if match else 1


def describe(doc):
    main = next((node for node in doc.nodes if node.tag == "main"), None)
    if not main:
        return None
    items = [node for node in main.children if node.id]
    # Older samples have no data-columns but have a full-width header.
    columns = main.attrs.get("data-columns")
    if columns is None:
        columns = next((span(node, "column") for node in items
                        if node.attrs.get("data-part") == "header"), 1)
    if not str(columns).isdecimal() or not 1 <= int(columns) <= 99:
        return None
    group = 0
    slots = []
    for node in main.children:
        if not node.id or node.attrs.get("data-part") in FIXED:
            group += 1
            continue
        slots.append({"id": node.id, "group": group, "width": span(node, "column")})
    return {"columns": int(columns), "slots": slots} if slots else None


def locations(doc, columns, replacements):
    main = next(node for node in doc.nodes if node.tag == "main")
    ordered = [doc.parts[replacements[node.id]["id"]] if node.id in replacements else node
               for node in main.children if node.id]
    widths = {item["id"]: item["width"] for item in replacements.values()}
    sizes = [(widths.get(node.id, span(node, "column")), span(node, "row")) for node in ordered]
    return {node.id: pos for node, pos in zip(ordered, position_grid(sizes, columns))}


def apply_plan(doc, plan, *, swaps=None, hypothesis=None):
    """Single shared transform for both layout-preview and atomic layout apply.

    - swaps: optional list of {"id", "kind", "variant"?, "override"?} applied in memory.
    - hypothesis: preview-only data override(s); caller MUST pass None for real commits.
    """
    import parts
    import tables
    from htmldoc import edit as doc_edit

    model = describe(doc)
    if not model:
        raise ValueError("현재 화면의 부품을 다시 확인해 주세요.")
    slot_ids = {s["id"] for s in model["slots"]}
    current = doc.source
    orig_data = {pid: parts.data(doc, node)[1] for pid, node in doc.parts.items()}
    hyp_ids = set()
    if hypothesis is not None:
        patches = hypothesis if isinstance(hypothesis, list) else [hypothesis]
        for patch in patches:
            if not isinstance(patch, dict):
                raise ValueError("가정 실험 형식이 올바르지 않아요.")
            if isinstance(patch.get("edits"), list):
                current, changed_ids = tables.set_cells(current, patch["edits"])
                hyp_ids.update(changed_ids)
                continue
            if not isinstance(patch.get("part_id"), str):
                raise ValueError("가정 실험 형식이 올바르지 않아요.")
            pid = patch["part_id"]
            if pid not in doc.parts:
                raise ValueError("가정 실험 대상 부품을 찾을 수 없어요.")
            values = patch.get("values")
            if not isinstance(values, dict):
                raise ValueError("가정 실험 값이 올바르지 않아요.")
            current, outcome = tables.edit_data(current, pid, values=values, force=True)
            hyp_ids.update(outcome.get("changed", [pid]))
    applied_swaps = []
    if swaps:
        if not isinstance(swaps, list):
            raise ValueError("부품 변경 정보가 올바르지 않아요.")
        catalog = parts.catalog()
        for entry in swaps:
            if not isinstance(entry, dict):
                raise ValueError("부품 변경 항목이 올바르지 않아요.")
            sid = entry.get("id")
            target_kind = entry.get("kind")
            if not isinstance(sid, str) or sid not in slot_ids:
                raise ValueError("현재 구역의 부품만 바꿀 수 있어요.")
            if not isinstance(target_kind, str) or target_kind not in catalog:
                raise ValueError("바꿀 부품 종류를 찾을 수 없어요.")
            cur_doc = Document(current)
            node = cur_doc.parts[sid]
            old_kind = node.attrs["data-part"]
            old_meta = catalog[old_kind]
            new_meta = catalog[target_kind]
            _, values = parts.data(cur_doc, node)
            reason = parts.incompatibility(old_meta, new_meta, values)
            if reason:
                raise ValueError(reason)
            variant = entry.get("variant")
            if not variant or not any(v["id"] == variant for v in new_meta["variants"]):
                variant = new_meta["variants"][0]["id"]
            if old_kind != target_kind or node.attrs["data-variant"] != variant:
                keep_override = entry.get("override")
                if keep_override is None:
                    keep_override = node.attrs.get("data-user-choice") == "true"
                current, _ = doc_edit(current, "swap", sid, kind=target_kind, variant=variant, override=bool(keep_override))
                applied_swaps.append({"id": sid, "from": old_kind, "to": target_kind, "variant": variant})
    result = arrange(Document(current), plan)
    after_doc = Document(result)
    for pid, node in after_doc.parts.items():
        if pid in hyp_ids:
            continue
        if pid in orig_data and parts.data(after_doc, node)[1] != orig_data[pid]:
            raise ValueError("배치 변경 중 부품 데이터가 달라져서 적용하지 않았어요.")
    return result, applied_swaps


def arrange(doc, plan):
    model = describe(doc)
    if not model or not isinstance(plan, list) or len(plan) != len(model["slots"]):
        raise ValueError("현재 화면의 부품을 다시 확인해 주세요.")
    slots = {slot["id"]: slot for slot in model["slots"]}
    changes = []
    seen = set()
    for dest, item in zip(model["slots"], plan):
        if not isinstance(item, dict):
            raise ValueError("배치 정보를 읽을 수 없어요.")
        key, width = item.get("id"), item.get("width")
        if (not isinstance(key, str) or key in seen or key not in slots
                or slots[key]["group"] != dest["group"]):
            raise ValueError("같은 구역의 부품을 한 번씩만 배치해 주세요.")
        if type(width) is not int or not 1 <= width <= model["columns"]:
            raise ValueError("이 화면의 열 수를 확인해 주세요.")
        seen.add(key)
    replacements = dict(zip(slots, plan))
    before = locations(doc, model["columns"], {})
    after = locations(doc, model["columns"], replacements)
    for dest, item in replacements.items():
        key, width = item["id"], item["width"]
        node, target = doc.parts[key], doc.parts[dest]
        updates = {}
        if width != slots[key]["width"]:
            rules = [rule for rule in node.attrs.get("style", "").split(";")
                     if rule.strip() and rule.partition(":")[0].strip().lower() != "grid-column"]
            updates["style"] = "; ".join([*rules, f"grid-column: span {width}"])
        if updates or before[key] != after[key] or node is not target:
            # Old descriptive locations may no longer match after reflow.
            row, column = after[key]
            updates["data-slot"] = f"{row}행 {column}열"
        fragment = doc.fragment(node)
        if updates:
            fragment = with_attrs(doc.source[node.start:node.body], updates) + doc.source[node.body:node.end]
        changes.append((target.start, target.end, fragment))
    result = splice(doc.source, changes)
    nested = {child.id for key in seen for child in doc.descendants(doc.parts[key])}
    guard(doc.source, result, seen | nested, relocating=True, intact=nested)
    if set(Document(result).parts) != set(doc.parts):
        raise ValueError("원래 부품이 모두 남아 있지 않아요.")
    return result
