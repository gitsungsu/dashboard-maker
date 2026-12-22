"""Export a standalone, offline interactive HTML snapshot with pre-rendered filter states."""
import argparse
import copy
import itertools
import json
import sys
from html import escape
from pathlib import Path

import check
import parts
import tables
from htmldoc import Document, atomic, read, splice, with_attrs

MAX_STATES = 36
MAX_EXPORT_BYTES = 5 * 1024 * 1024

EXPORT_CSS = """
.dm-filter-banner { position: sticky; top: 8px; z-index: 10; display: flex; align-items: center; justify-content: center; gap: 8px; width: fit-content; max-width: calc(100% - 24px); margin: 0 auto 12px; padding: 8px 16px; border: 1px solid var(--dm-accent); border-radius: 16px; background: var(--dm-surface); color: var(--dm-ink); font-size: 13px; font-weight: 600; flex-wrap: wrap; }
.dm-filter-banner[hidden] { display: none; }
.dm-filter-banner button { font: inherit; font-size: 12px; padding: 4px 12px; min-height: 28px; border: 1px solid var(--dm-accent); border-radius: 12px; background: var(--dm-surface); color: var(--dm-accent); cursor: pointer; }
.dm-filter-banner button:focus-visible { outline: 2px solid var(--dm-accent); outline-offset: 2px; }
.dm-filter-note { margin: 8px 0 0; padding: 4px 8px; border-radius: 8px; font-size: 12px; background: var(--dm-bg); color: var(--dm-muted); }
.dm-filter-error { margin: 8px 0 0; padding: 4px 8px; border-radius: 8px; font-size: 12px; background: var(--dm-bg); color: var(--dm-ink); }
.dm-filter-fixed { display: block; margin-top: 4px; font-size: 12px; color: var(--dm-muted); }
.dm-sr-only { position: absolute; width: 0; height: 0; padding: 0; margin: 0; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
""".strip()

INTERACTIVE_JS = """
(() => {
  const payloadNode = document.getElementById("dm-views");
  const main = document.querySelector("main");
  if (!payloadNode || !main) return;
  const spec = JSON.parse(payloadNode.textContent);
  const views = spec.views || {};
  const originals = new Map();
  const controlIds = new Set((spec.controls || []).map(c => c.id));
  for (const node of document.querySelectorAll("[data-part-id]")) {
    const pid = node.dataset.partId;
    if (!controlIds.has(pid)) originals.set(pid, node.outerHTML);
  }
  const banner = document.createElement("div");
  banner.className = "dm-filter-banner";
  banner.setAttribute("role", "status");
  banner.setAttribute("aria-live", "polite");
  banner.hidden = true;
  main.before(banner);

  function restoreOriginals() {
    for (const [pid, html] of originals) {
      const cur = document.querySelector('[data-part-id="' + CSS.escape(pid) + '"]');
      if (!cur || controlIds.has(pid)) continue;
      const tpl = document.createElement("template");
      tpl.innerHTML = html;
      if (tpl.content.firstElementChild) cur.replaceWith(tpl.content.firstElementChild);
    }
    for (const n of document.querySelectorAll("[data-dm-view-note]")) n.remove();
  }

  function resetControls() {
    for (const c of spec.controls || []) {
      const el = document.querySelector('[data-part-id="' + CSS.escape(c.id) + '"]');
      if (!el || c.excluded) continue;
      if (c.kind === "filter-bar") {
        const sel = el.querySelector('select[data-filter-role="category"]');
        if (sel) sel.value = "";
      } else if (c.compact) {
        const sel = el.querySelector('select[data-filter-role="half"]');
        if (sel) sel.value = "";
      } else {
        const s = el.querySelector('select[data-filter-role="start"]');
        const e = el.querySelector('select[data-filter-role="end"]');
        if (s) s.selectedIndex = 0;
        if (e) e.selectedIndex = Math.max(0, e.options.length - 1);
      }
    }
  }

  function currentKey() {
    const parts = [];
    const labels = [];
    for (const c of spec.controls || []) {
      if (c.excluded) continue;
      const el = document.querySelector('[data-part-id="' + CSS.escape(c.id) + '"]');
      if (!el) continue;
      if (c.kind === "filter-bar") {
        const sel = el.querySelector('select[data-filter-role="category"]');
        const val = sel ? sel.value : "";
        parts.push(c.id + "=" + val);
        if (val) labels.push(c.label + " " + val);
      } else if (c.compact) {
        const sel = el.querySelector('select[data-filter-role="half"]');
        const val = sel ? sel.value : "";
        parts.push(c.id + "=" + val);
        if (val === "first") labels.push(c.label + " 앞 절반");
        else if (val === "second") labels.push(c.label + " 뒤 절반");
      } else {
        const s = el.querySelector('select[data-filter-role="start"]');
        const e = el.querySelector('select[data-filter-role="end"]');
        if (!s || !e || !s.options.length) continue;
        const lo = Math.min(s.selectedIndex, e.selectedIndex);
        const hi = Math.max(s.selectedIndex, e.selectedIndex);
        if (lo > 0 || hi < e.options.length - 1) {
          parts.push(c.id + "=" + lo + ":" + hi);
          labels.push(s.options[lo].value + "~" + s.options[hi].value);
        } else {
          parts.push(c.id + "=");
        }
      }
    }
    return {key: parts.join("|"), labels};
  }

  function applyState() {
    const {key, labels} = currentKey();
    restoreOriginals();
    if (!labels.length) {
      banner.hidden = true;
      banner.replaceChildren();
      return;
    }
    const state = views[key];
    if (!state) return;
    for (const [pid, html] of Object.entries(state.parts || {})) {
      if (controlIds.has(pid)) continue;
      const cur = document.querySelector('[data-part-id="' + CSS.escape(pid) + '"]');
      if (!cur) continue;
      const tpl = document.createElement("template");
      tpl.innerHTML = html;
      if (tpl.content.firstElementChild) cur.replaceWith(tpl.content.firstElementChild);
    }
    for (const [pid, text] of Object.entries(state.skipped || {})) {
      const cur = document.querySelector('[data-part-id="' + CSS.escape(pid) + '"]');
      if (!cur) continue;
      const p = document.createElement("p");
      p.className = "dm-filter-note";
      p.dataset.dmViewNote = "true";
      p.textContent = text;
      cur.append(p);
    }
    for (const [pid, text] of Object.entries(state.errors || {})) {
      const cur = document.querySelector('[data-part-id="' + CSS.escape(pid) + '"]');
      if (!cur) continue;
      const p = document.createElement("p");
      p.className = "dm-filter-error";
      p.dataset.dmViewNote = "true";
      p.textContent = text;
      cur.append(p);
    }
    const span = document.createElement("span");
    span.textContent = labels.join(" · ") + "만 보는 중";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "필터 끄기";
    btn.addEventListener("click", () => {
      resetControls();
      applyState();
      document.querySelector("select[data-filter-column]:enabled")?.focus();
    });
    banner.replaceChildren(span, btn);
    banner.hidden = false;
  }

  document.addEventListener("change", event => {
    const target = event.target;
    if (target instanceof Element && target.matches("select[data-filter-column]")) {
      applyState();
    }
  });
  // Browsers may restore the chosen options after going back to this page.
  window.addEventListener("pageshow", applyState);
})();
""".strip()


def connected_controls(doc, data):
    """Return metadata for every connected filter-bar/date-range part in document order."""
    out = []
    if not data:
        return out
    for node in doc.parts.values():
        kind = node.attrs.get("data-part")
        variant = node.attrs.get("data-variant")
        if (kind, variant) not in tables.CONTROL_TARGETS:
            continue
        vals = json.loads(node.attrs.get("data-values", "{}"))
        ctrl = vals.get("control") if isinstance(vals, dict) else None
        if not isinstance(ctrl, dict):
            continue
        tbl, col, opts = tables.validate_control(data, kind, variant, ctrl)
        out.append({
            "id": node.id,
            "name": node.name,
            "kind": kind,
            "variant": variant,
            "table": ctrl["table"],
            "column": col["key"],
            "label": col["name"],
            "col_type": col["type"],
            "options": opts,
        })
    return out


def _choice_list(ctrl, *, compact=False):
    opts = ctrl["options"]
    if ctrl["kind"] == "filter-bar":
        return [("", None, "")] + [(v, {"table": ctrl["table"], "column": ctrl["column"], "in": [v]}, f"{ctrl['label']} {v}") for v in opts]
    n = len(opts)
    if compact:
        mid = (n + 1) // 2
        return [
            ("", None, ""),
            ("first", {"table": ctrl["table"], "column": ctrl["column"], "in": opts[:mid]}, f"{ctrl['label']} 앞 절반"),
            ("second", {"table": ctrl["table"], "column": ctrl["column"], "in": opts[mid:]}, f"{ctrl['label']} 뒤 절반"),
        ]
    out = []
    for lo in range(n):
        for hi in range(lo, n):
            if lo == 0 and hi == n - 1:
                out.append(("", None, ""))
            else:
                out.append((f"{lo}:{hi}", {"table": ctrl["table"], "column": ctrl["column"], "in": opts[lo:hi + 1]},
                            f"{opts[lo]}~{opts[hi]}"))
    return out


def plan_states(doc, data, *, without=()):
    """Compute state count, compaction decision, and combinations for interactive export."""
    ctrls = connected_controls(doc, data)
    excluded = {pid for pid in without if any(c["id"] == pid for c in ctrls)}
    active = [c for c in ctrls if c["id"] not in excluded]
    total_rows = sum(len(t["rows"]) for t in (data or {}).get("tables", {}).values())

    def product_count(compact):
        total = 1
        for c in active:
            total *= len(_choice_list(c, compact=compact))
        return total

    raw_states = product_count(False) if active else 0
    compact_time = False
    state_count = raw_states
    if raw_states > MAX_STATES and any(c["kind"] == "date-range" for c in active):
        compact_count = product_count(True)
        compact_time = True
        state_count = compact_count

    can_export = bool(active) and state_count <= MAX_STATES
    if not ctrls:
        reason = "연결된 필터가 없어 움직이는 HTML을 만들 수 없어요."
    elif not active:
        reason = "모든 필터가 제외되어 있어요. 최소 하나의 필터를 남겨 주세요."
    elif state_count > MAX_STATES:
        reason = f"필터 상태가 {state_count}개라 한도({MAX_STATES}개)를 넘어요. 제외할 필터를 골라 주세요."
    else:
        reason = ""

    meta_controls = [
        {
            "id": c["id"],
            "name": c["name"],
            "kind": c["kind"],
            "label": c["label"],
            "options_count": len(c["options"]),
            "excluded": c["id"] in excluded,
            "compact": compact_time and c["kind"] == "date-range" and c["id"] not in excluded,
        }
        for c in ctrls
    ]

    combinations = []
    if can_export:
        per_ctrl = [[(c["id"], *ch) for ch in _choice_list(c, compact=compact_time)] for c in active]
        for combo in itertools.product(*per_ctrl):
            key = "|".join(f"{cid}={token}" for cid, token, _, _ in combo)
            filters = [flt for _, _, flt, _ in combo if flt is not None]
            labels = [lbl for _, _, flt, lbl in combo if flt is not None and lbl]
            if not filters:
                continue
            combinations.append({"key": key, "filters": filters, "labels": labels})

    return {
        "controls": meta_controls,
        "active_count": len(active),
        "excluded_ids": sorted(excluded),
        "raw_states": raw_states,
        "state_count": state_count,
        "max_states": MAX_STATES,
        "compact_time": compact_time,
        "can_export": can_export,
        "reason": reason,
        "total_rows": total_rows,
        "combinations": combinations,
    }


def verify_state(source, data, res, filters, orig_fix_keys, state_label):
    """Build a temporary document for one filter state with matching where clauses and run check.static."""
    temp_doc = Document(source)
    changes = []
    for pid, frag in (res.get("parts") or {}).items():
        node = temp_doc.parts.get(pid)
        if node:
            changes.append((node.start, node.end, frag))
    temp_html = splice(source, changes) if changes else source

    # Augment dm-data items with the same filter conditions so check.static verifies derived values strictly.
    temp_data = copy.deepcopy(data)
    error_ids = set((res.get("errors") or {}).keys())
    resolved = []
    for f in filters:
        src_tbl = data["tables"][f["table"]]
        src_col = tables.column(src_tbl, f["column"])
        resolved.append((f, src_col["name"], src_col["type"]))

    part_to_item = {}
    for node, values, item in tables.bound(temp_doc, data):
        part_to_item[node.id] = values.get("item")

    for pid, frag in (res.get("parts") or {}).items():
        if pid in error_ids:
            continue
        item_key = part_to_item.get(pid)
        if not item_key or item_key not in temp_data["items"]:
            continue
        item = temp_data["items"][item_key]
        part_tbl = data["tables"][item["table"]]
        extra_where = []
        for f, col_name, col_type in resolved:
            if f["table"] == item["table"]:
                extra_where.append([f["column"], "in", f["in"]])
            else:
                match_col = next(
                    (c for c in part_tbl["columns"] if c["name"] == col_name and c["type"] == col_type),
                    None,
                )
                if match_col:
                    extra_where.append([match_col["key"], "in", f["in"]])
        if extra_where:
            item["where"] = [*item.get("where", []), *extra_where]

    data_node = tables.script(Document(temp_html))
    if data_node:
        temp_html = splice(temp_html, [(data_node.body, data_node.close, tables.encode(temp_data))])

    findings = check.static(temp_html)
    new_fix = [
        f for f in findings
        if f["level"] == "고쳐야 함" and (f["rule"], f["part_id"]) not in orig_fix_keys
    ]
    if new_fix:
        first = new_fix[0]
        raise ValueError(f"필터 상태 ‘{state_label}’ 검사에 실패했어요 ({first['part']}): {first['message']}")


def _rewrite_export_controls(source, controls_meta, ctrl_defs):
    """Adjust excluded or compacted filter controls in the exported copy only."""
    doc = Document(source)
    by_id = {c["id"]: c for c in ctrl_defs}
    changes = []
    for meta in controls_meta:
        pid = meta["id"]
        node = doc.parts.get(pid)
        if not node:
            continue
        c = by_id[pid]
        if meta["excluded"]:
            frag = doc.fragment(node)
            # Disable selects and mark fixed note
            frag = frag.replace("<select ", "<select disabled ", 1) if frag.count("<select ") == 1 else frag.replace("<select ", "<select disabled ")
            note = '<small class="dm-filter-fixed">이 파일에서는 전체로 고정</small>'
            end_idx = frag.rfind("</")
            if end_idx > 0:
                frag = frag[:end_idx] + note + frag[end_idx:]
            changes.append((node.start, node.end, frag))
        elif meta["compact"]:
            t = escape(str(c["table"]), quote=True)
            col = escape(str(c["column"]), quote=True)
            lbl = escape(str(c["label"]))
            opts = c["options"]
            mid = (len(opts) + 1) // 2
            first_range = f"{opts[0]}~{opts[mid - 1]}" if mid > 0 else ""
            second_range = f"{opts[mid]}~{opts[-1]}" if mid < len(opts) else ""
            new_controls = (
                f'<label>{lbl} <select class="dm-control" data-filter-table="{t}" '
                f'data-filter-column="{col}" data-filter-role="half">'
                f'<option value="">전체</option>'
                f'<option value="first">앞 절반 ({escape(first_range)})</option>'
                f'<option value="second">뒤 절반 ({escape(second_range)})</option>'
                f'</select></label>'
            )
            fields, values = parts.data(doc, node)
            rebuilt = parts.render(
                node.attrs["data-part"], node.attrs["data-variant"],
                part_id=node.id, name=node.name, slot=node.attrs["data-slot"],
                style=node.attrs.get("style", ""), fields=fields, values=values,
            )
            # Replace generated select labels inside the fragment
            start_lbl = rebuilt.find("<label>")
            end_lbl = rebuilt.rfind("</label>")
            if start_lbl >= 0 and end_lbl >= 0:
                rebuilt = rebuilt[:start_lbl] + new_controls + rebuilt[end_lbl + len("</label>"):]
            if node.attrs.get("data-user-choice") == "true":
                root = Document(rebuilt).parts[node.id]
                rebuilt = with_attrs(rebuilt[:root.body], {"data-user-choice": "true"}) + rebuilt[root.body:]
            changes.append((node.start, node.end, rebuilt))
    return splice(source, changes) if changes else source


def build_interactive(source, *, without=()):
    """Build a standalone offline interactive HTML string and return (html, info)."""
    doc = Document(source)
    data = tables.load(doc)
    if not data:
        raise ValueError("이 시안에는 원본 표가 없어 움직이는 HTML을 만들 수 없어요.")
    plan = plan_states(doc, data, without=without)
    if not plan["can_export"]:
        raise ValueError(plan["reason"])

    orig_fix_keys = {(f["rule"], f["part_id"]) for f in check.static(source) if f["level"] == "고쳐야 함"}
    ctrl_defs = connected_controls(doc, data)
    excluded_set = set(plan["excluded_ids"])

    views = {}
    for combo in plan["combinations"]:
        res = tables.view(source, combo["filters"])
        verify_state(source, data, res, combo["filters"], orig_fix_keys, " · ".join(combo["labels"]))
        # Strip control parts from view fragments so <select> elements are never replaced
        clean_parts = {pid: frag for pid, frag in (res.get("parts") or {}).items()
                       if pid not in {c["id"] for c in ctrl_defs}}
        views[combo["key"]] = {
            "parts": clean_parts,
            "skipped": res.get("skipped") or {},
            "errors": res.get("errors") or {},
        }

    html = _rewrite_export_controls(source, plan["controls"], ctrl_defs)
    payload = {"controls": plan["controls"], "views": views}
    encoded_views = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")

    head_end = html.lower().rfind("</head>")
    if head_end < 0:
        raise ValueError("HTML 머리말(</head>)을 찾지 못했어요.")
    html = (
        html[:head_end]
        + f'<style id="dm-export-css">\n{EXPORT_CSS}\n</style>\n'
        + f'<script id="dm-views" type="application/json">{encoded_views}</script>\n'
        + html[head_end:]
    )
    body_end = html.lower().rfind("</body>")
    if body_end < 0:
        raise ValueError("HTML 본문 끝(</body>)을 찾지 못했어요.")
    html = (
        html[:body_end]
        + f'<script id="dm-interactive-js">\n{INTERACTIVE_JS}\n</script>\n'
        + html[body_end:]
    )

    size_bytes = len(html.encode("utf-8"))
    if size_bytes > MAX_EXPORT_BYTES:
        raise ValueError(f"완성된 파일이 5MB를 넘어요 ({size_bytes / 1_048_576:.2f}MB). 제외할 필터를 골라 상태를 줄여 주세요.")

    # Confirm final exported file introduces no new static errors
    final_new_fix = [
        f for f in check.static(html)
        if f["level"] == "고쳐야 함" and (f["rule"], f["part_id"]) not in orig_fix_keys
    ]
    if final_new_fix:
        raise ValueError("내보낸 파일 검사에 실패했어요: " + final_new_fix[0]["message"])

    info = {
        "state_count": plan["state_count"],
        "raw_states": plan["raw_states"],
        "compact_time": plan["compact_time"],
        "excluded_ids": sorted(excluded_set),
        "total_rows": plan["total_rows"],
        "size_bytes": size_bytes,
    }
    return html, info


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="필터가 움직이는 독립 HTML 내보내기")
    parser.add_argument("draft", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--without", nargs="*", default=[], help="전체로 고정할 필터 부품 번호")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        source = read(args.draft)
        if args.out.exists() and (args.out.resolve() == args.draft.resolve() or 'id="dm-views"' not in read(args.out)):
            raise ValueError("같은 이름의 파일이 이미 있어요. 다른 이름을 적어 주세요.")
        html, info = build_interactive(source, without=args.without)
        atomic(args.out, html)
        if args.json:
            print(json.dumps({**info, "out": str(args.out)}, ensure_ascii=False, indent=2))
        else:
            note = " (기간을 앞 절반/뒤 절반으로 줄였어요.)" if info["compact_time"] else ""
            print(f"{args.out}\n상태 {info['state_count']}개{note} · 원본 표 {info['total_rows']}행 · {info['size_bytes'] / 1024:.1f}KB")
        return 0
    except (ValueError, OSError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
