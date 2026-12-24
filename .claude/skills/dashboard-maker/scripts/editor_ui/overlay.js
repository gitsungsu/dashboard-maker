
(() => {
  if (window.top !== window || document.querySelector("dashboard-maker-editor")) return;
  const config = window.__dmConfig || JSON.parse(document.getElementById("dm-editor-config").textContent);
  const draft = config.mode === "draft";
  const host = document.createElement("dashboard-maker-editor");
  host.style.cssText = "all:initial!important;position:fixed!important;z-index:2147483647!important;inset:0!important;pointer-events:none!important";
  document.documentElement.append(host);
  const shadow = host.attachShadow({mode: "open"});
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const editor = el("div", undefined, draft ? "editor draft" : "editor");
  shadow.append(el("style", config.css), editor);
  // Only the draft reserves a side column. Other pages may position parts against the viewport.
  const narrow = matchMedia("(max-width: 699px)");
  const html = "html:has(> dashboard-maker-editor";
  const editorStyle = el("style",
    html + "[data-docked]){padding-right:calc(min(358px,34vw) + 24px)!important;padding-top:52px!important}" +
    html + "[data-sheet]){padding-bottom:calc(min(56vh,500px) + 64px)!important}" +
    ".dm-filter-note{margin:8px 0 0;padding:4px 8px;border-radius:8px;font-size:12px;color:light-dark(#8a4509,#f4bd80);background:light-dark(#fff3df,#3a2c18)}" +
    ".dm-filter-error{margin:8px 0 0;padding:4px 8px;border-radius:8px;font-size:12px;color:light-dark(#a12828,#f3a1a1);background:light-dark(#fceaea,#3b2325)}");
  editorStyle.setAttribute("data-dm-editor-style", "true");
  document.head.append(editorStyle);
  const key = "dashboard-maker:" + location.pathname;
  let saved = {};
  try { saved = JSON.parse(sessionStorage.getItem(key) || "{}"); } catch {}
  const store = (data) => { try { sessionStorage.setItem(key, JSON.stringify(data)); } catch {} };
  let version = draft ? config.version : null;
  let external = saved.external;
  let scheme = saved.scheme || "auto";
  let enabled = saved.enabled ?? true;
  let collapsed = true, side = "right";
  let selected = null, hover = null, details = null, original = null, drag = null, resizeDrag = null, inlineEditor = null;
  let multiSelect = new Set();
  let notes = [], savedPreviews = [], previews = new Map(), toastTimer, selectionRequest = 0, mutating = false;
  let mutationTail = Promise.resolve();
  let historyState = {undo: false, redo: false, index: 0, history: []};
  const toggle = button("", () => setEnabled(!enabled), "toggle");
  const showPanel = button("메모 보기", () => {
    ideas.hide();
    collapsed = false;
    drawPanel();
    paint();
    revealSelection();
  }, "show-panel");
  const panel = el("aside", undefined, "panel");
  panel.setAttribute("aria-label", "부품 편집");
  const box = el("div", undefined, "box");
  const resizeHandle = el("div", undefined, "resize-handle");
  resizeHandle.setAttribute("aria-hidden", "true");
  box.append(resizeHandle);
  const resizeGhost = el("div", undefined, "resize-ghost");
  resizeGhost.hidden = true;
  const multiBoxes = el("div", undefined, "multi-boxes");
  const dropLine = el("div", undefined, "drop-line");
  dropLine.hidden = true;
  const canvasBar = el("div", undefined, "canvas-toolbar");
  canvasBar.hidden = true;
  const bulkBar = el("div", undefined, "bulk-bar");
  bulkBar.hidden = true;
  const tag = el("div", undefined, "tag");
  const toast = el("div", undefined, "toast");
  toast.setAttribute("role", "status");
  toast.setAttribute("aria-live", "polite");
  const pins = el("div");
  const filterBanner = el("div", undefined, "filter-banner");
  filterBanner.hidden = true;
  editor.append(toggle, showPanel, panel, box, resizeGhost, multiBoxes, dropLine, canvasBar, bulkBar, tag, pins, filterBanner, toast);
  toast.hidden = true;

  function button(label, action, cls) {
    const node = el("button", label, cls);
    node.type = "button";
    node.addEventListener("click", async () => {
      try { await action(); } catch (error) { message(error.message); }
    });
    return node;
  }

  async function api(action, data = {}) {
    if (!draft) {
      const reply = await window.__dmAction(action, data);
      if (reply?.error) throw new Error(reply.error);
      return reply;
    }
    const result = await fetch("/api/" + action, {
      method: "POST", headers: {"Content-Type": "application/json", "X-DM-Token": config.token},
      body: JSON.stringify({version, ...data}),
    });
    const payload = await result.json();
    if (result.status === 409) {
      if (draft) {
        try {
          const synced = await fetch("/api/sync", {
            method: "POST", headers: {"Content-Type": "application/json", "X-DM-Token": config.token},
            body: JSON.stringify({}),
          }).then(r => r.json());
          if (synced?.html) {
            await applyLiveSync(synced, selected?.dataset.partId, payload.error);
          } else reload(selected?.dataset.partId, payload.error);
        } catch { reload(selected?.dataset.partId, payload.error); }
      } else reload(selected?.dataset.partId, payload.error);
    }
    if (!result.ok) throw new Error(payload.error);
    return payload;
  }

  function persist(extra = {}) {
    store({enabled, external, scheme, ...extra});
  }

  function reload(id, notice) {
    persist({id, y: scrollY, x: scrollX, notice});
    location.reload();
  }

  function message(text, undo = false) {
    clearTimeout(toastTimer);
    toast.replaceChildren(document.createTextNode(text));
    if (undo) toast.append(button("실행 취소", () => timeline("undo")));
    toast.hidden = false;
    positionToast();
    toastTimer = setTimeout(() => { toast.hidden = true; }, 6500);
  }

  function closeInlineEdit() {
    if (inlineEditor) {
      const node = inlineEditor;
      inlineEditor = null;
      node.remove();
    }
  }

  function clearMultiSelect() {
    multiSelect.clear();
    multiBoxes.replaceChildren();
    bulkBar.hidden = true;
  }

  let filterActive = false;
  let filterOriginals = new Map();

  async function applyLiveSync(sync, selectedId, notice) {
    if (!draft || !sync?.html) return reload(selectedId, notice);
    if (filterActive) clearFilters(false);
    closeInlineEdit();
    const keepX = scrollX, keepY = scrollY;
    // Fetch fresh inspector details BEFORE mutating the DOM so canvas & panel update in one atomic tick.
    // Re-check selectionRequest if the user clicks another part while awaiting so we never revert selection (Step E).
    let desiredId = selectedId;
    let reqBeforeFetch = selectionRequest;
    let preloaded = null;
    while (desiredId) {
      try { preloaded = await api("part", {id: desiredId}); } catch { preloaded = null; }
      if (selectionRequest !== reqBeforeFetch) {
        reqBeforeFetch = selectionRequest;
        desiredId = selected?.dataset.partId || null;
        preloaded = null;
        continue;
      }
      break;
    }
    const parsed = new DOMParser().parseFromString(sync.html, "text/html");
    // Swap draft styles in <head>, preserving editor-injected styles.
    for (const style of [...document.head.querySelectorAll("style")]) {
      if (style.dataset.dmEditorStyle || style.id === "dm-preview-scheme" || style.id === "dm-preview-viewport") continue;
      style.remove();
    }
    const anchor = document.head.querySelector("style[data-dm-editor-style], #dm-preview-scheme, #dm-preview-viewport");
    for (const style of parsed.head.querySelectorAll("style")) {
      const clone = document.importNode(style, true);
      if (anchor) anchor.before(clone);
      else document.head.append(clone);
    }
    // Keep title & project metadata script synced.
    if (parsed.title) document.title = parsed.title;
    const oldMeta = document.getElementById("dm-project");
    const newMeta = parsed.getElementById("dm-project");
    if (newMeta) {
      const importedMeta = document.importNode(newMeta, true);
      if (oldMeta) oldMeta.replaceWith(importedMeta);
      else document.head.append(importedMeta);
    }
    const oldData = document.getElementById("dm-data");
    const newData = parsed.getElementById("dm-data");
    if (newData) {
      const importedData = document.importNode(newData, true);
      if (oldData) oldData.replaceWith(importedData);
      else document.head.append(importedData);
    } else if (oldData) {
      oldData.remove();
    }
    // Replace draft body content cleanly while preserving our host (which lives on documentElement).
    const nextNodes = [...parsed.body.childNodes].filter(n => n.localName !== "script" && n.localName !== "dashboard-maker-editor")
      .map(n => document.importNode(n, true));
    document.body.replaceChildren(...nextNodes);
    // Update in-memory editor state.
    version = sync.version;
    external = sync.external;
    config.version = sync.version;
    config.layout = sync.layout;
    config.inventory = sync.inventory;
    config.theme = sync.theme;
    config.hasTable = Boolean(sync.hasTable);
    if ("questions" in sync) config.questions = sync.questions;
    historyState = {undo: Boolean(sync.undo), redo: Boolean(sync.redo), index: sync.index ?? 0, history: sync.history || []};
    studio.syncToolbar(historyState);
    clearMultiSelect();
    hover = null;
    if (desiredId) {
      const nextNode = partById(desiredId);
      if (nextNode && preloaded) {
        ++selectionRequest;
        selected = nextNode;
        collapsed = false;
        hover = null;
        details = preloaded;
        drawPanel();
        paint();
        revealSelection();
        if (config.hasTable) tracePart(desiredId);
        else sourceTable.highlight(null);
      } else {
        selected = null;
        details = null;
        collapsed = true;
        sourceTable.highlight(null);
      }
    } else {
      selected = null;
      details = null;
      if (!collapsed) drawPanel();
      sourceTable.highlight(null);
    }
    sourceTable.syncVisibility();
    if (config.hasTable) await sourceTable.reload();
    if (!ideas.rail.hidden) ideas.show();
    paint();
    studio.paintGrid();
    studio.refreshHealth();
    requestAnimationFrame(() => scrollTo(keepX, keepY));
    if (notice) {
      if (typeof notice === "string") message(notice);
      else message(notice.text || notice, notice.undo);
    }
  }

  function setEnabled(value) {
    if (!value && sourceTable.isOpen()) {
      if (!sourceTable.close()) {
        message("원본 표에 잘못된 입력이 있어 편집기를 끌 수 없어요. 값을 고치거나 Esc로 취소해 주세요.");
        return;
      }
    }
    enabled = value;
    studio.syncEnabled(value);
    if (!value) {
      if (filterActive) clearFilters(true);
      ideas.hide();
      clearDrag();
      closeInlineEdit();
      clearMultiSelect();
      canvasBar.hidden = true;
    } else if (collapsed) ideas.show();
    toggle.textContent = value ? "에디터 끄기" : "에디터 켜기";
    toggle.setAttribute("aria-pressed", String(value));
    editor.classList.toggle("editor-on", value);
    if (!value) {
      hover = null;
      toast.hidden = true;
      for (const [node, entry] of previews) resetPreview(node, entry);
    } else {
      for (const [node, entry] of previews) applyPreview(node, entry.original, entry.patch);
    }
    persist();
    paint();
    if (value) {
      drawPanel();
      revealSelection();
      paint();
    }
  }

  const candidate = draft ? "[data-part-id]" :
    "main,header,footer,nav,aside,section,article,table,figure,canvas,svg,button,[role=button],[role=region],[role=table],[role=img],.card,[class*=card i],[data-testid]";
  const insidePreview = (node) => node?.localName === "dashboard-maker-preview";
  function pick(target) {
    if (!(target instanceof Element)) return null;
    if (insidePreview(target)) return [...previews.keys()].find(node => previews.get(node).host === target);
    if (draft) return target.closest(candidate);
    for (let node = target; node && node !== document.body; node = node.parentElement) {
      if (node.matches(candidate) || node.querySelector(":scope > h1,:scope > h2,:scope > h3,:scope > h4")) return node;
    }
    return null;
  }

  function safeText(node) {
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    const fragments = [];
    while (walker.nextNode()) {
      const item = walker.currentNode;
      const parent = item.parentElement;
      if (!parent || parent.closest("input,textarea,select,script,style,[hidden],[aria-hidden=true],[contenteditable],[role=textbox],dashboard-maker-preview")) continue;
      const rect = document.createRange();
      rect.selectNodeContents(item);
      const style = getComputedStyle(parent);
      if (!rect.getClientRects().length || style.visibility !== "visible" || style.opacity === "0") continue;
      fragments.push(item.textContent);
    }
    return fragments.join(" ").replace(/\s+/g, " ").trim().slice(0, 300);
  }

  function nameOf(node) {
    if (draft) return node.dataset.name || "부품";
    if (previews.has(node)) return previews.get(node).original.name;
    const labels = {MAIN: "본문", HEADER: "머리말", FOOTER: "바닥글", SECTION: "구역",
      NAV: "이동 메뉴", ASIDE: "곁 영역", ARTICLE: "카드", TABLE: "표", BUTTON: "버튼",
      FIGURE: "그림", CANVAS: "그래프", svg: "그림"};
    const roles = {main: "본문", navigation: "이동 메뉴", table: "표", button: "버튼", img: "그림", region: "구역"};
    const heading = node.querySelector("caption,h1,h2,h3,h4,h5,h6");
    const text = (heading && safeText(heading)) || node.getAttribute("aria-label") || safeText(node);
    const label = roles[node.getAttribute("role")] || labels[node.tagName] ||
      (/card/i.test(String(node.className)) ? "카드" : "화면 영역");
    return text ? label + " · " + text.slice(0, 48) : label;
  }

  function slotOf(node) {
    if (draft) {
      const group = [...(node.parentElement?.children || [])].filter(item => item.matches(candidate));
      const label = node.dataset.slot || "자리";
      return group.length > 1 ? label + " · 현재 묶음에서 " + (group.indexOf(node) + 1) + "번째" : label;
    }
    const rect = visibleNode(node).getBoundingClientRect();
    const x = (rect.left + rect.width / 2) / innerWidth;
    const y = (rect.top + rect.height / 2) / innerHeight;
    return (x < .34 ? "왼쪽" : x > .66 ? "오른쪽" : "가운데") +
      (y < .34 ? " 위" : y > .66 ? " 아래" : " 중간");
  }

  function visibleNode(node) {
    const replacement = previews.get(node)?.host;
    return replacement?.isConnected ? replacement : node;
  }
  function partById(id) {
    return id ? document.querySelector("[data-part-id=\"" + CSS.escape(id) + "\"]") : null;
  }

  function rectOf(node) {
    const rect = visibleNode(node).getBoundingClientRect();
    return {x: rect.x, y: rect.y, width: rect.width, height: rect.height};
  }

  function cssPath(node) {
    const path = [];
    for (let item = node; item && item.nodeType === 1; item = item.parentElement) {
      if (item.id && document.querySelectorAll("#" + CSS.escape(item.id)).length === 1) {
        path.unshift("#" + CSS.escape(item.id));
        break;
      }
      let type = 1;
      for (let prior = item.previousElementSibling; prior; prior = prior.previousElementSibling) {
        if (prior.localName === item.localName) type++;
      }
      path.unshift(CSS.escape(item.localName) + ":nth-of-type(" + type + ")");
    }
    return path.join(" > ");
  }

  function query(path) {
    try { return document.querySelector(path); } catch { return null; }
  }

  function excerpt(node) {
    const clone = node.cloneNode(true);
    for (const item of [clone, ...clone.querySelectorAll("*")]) {
      if (item.matches("script,style,dashboard-maker-preview")) {
        if (item === clone) return "";
        item.remove();
        continue;
      }
      if (item.matches("textarea,[contenteditable]")) item.textContent = "";
      for (const attr of [...item.attributes]) {
        if (/^on/i.test(attr.name) || /^(value|checked|selected|srcdoc|data-value|data-password)$/i.test(attr.name)) item.removeAttribute(attr.name);
      }
    }
    const encoder = new TextEncoder();
    return new TextDecoder().decode(encoder.encode(clone.outerHTML).slice(0, 2048)).replace(/\uFFFD$/, "");
  }

  function describe(node) {
    return {name: nameOf(node), slot: slotOf(node), path: cssPath(node),
      testid: node.getAttribute("data-testid"), element_id: node.id, classes: [...node.classList].slice(0, 12),
      tag: node.localName, text: safeText(node), outerHTML: excerpt(node), rect: rectOf(node),
      viewport: {width: innerWidth, height: innerHeight}, react: dmReactSource.collect(node)};
  }

  function place(overlay, rect) {
    Object.assign(overlay.style, {left: rect.x + "px", top: rect.y + "px",
      width: rect.width + "px", height: rect.height + "px"});
  }

  function chooseSide(node) {
    const rect = rectOf(node);
    side = rect.x + rect.width / 2 > innerWidth / 2 ? "left" : "right";
  }

  function revealSelection() {
    panel.classList.remove("sheet-top");
    if (!selected || panel.hidden || !narrow.matches) return;
    const node = visibleNode(selected);
    node.scrollIntoView({block: "nearest", inline: "nearest", behavior: "instant"});
    const rect = node.getBoundingClientRect();
    const bottom = panel.getBoundingClientRect().top - 8;
    const top = 40;
    const scroll = rect.height > bottom - top || rect.top < top
      ? rect.top - top : Math.max(0, rect.bottom - bottom);
    if (scroll) window.scrollBy({top: scroll, behavior: "instant"});
    // Viewport-fixed parts cannot move with the page.
    const remaining = node.getBoundingClientRect();
    if (remaining.bottom > bottom && remaining.top >= panel.offsetHeight + 24) {
      panel.classList.add("sheet-top");
    }
  }

  function positionToast() {
    if (toast.hidden) return;
    toast.classList.remove("at-top");
    if (tag.hidden) return;
    const a = toast.getBoundingClientRect(), b = tag.getBoundingClientRect();
    if (a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom) {
      toast.classList.add("at-top");
    }
  }

  function paintCanvasToolbar(node, rect) {
    if (!draft || !node || !enabled || narrow.matches || multiSelect.size > 0 || drag?.moved || resizeDrag) {
      canvasBar.hidden = true;
      return;
    }
    const cols = config.layout?.columns || 4;
    const styleMatch = (node.getAttribute("style") || "").match(/\bgrid-column\s*:\s*span\s+(\d+)/);
    const curSpan = styleMatch ? parseInt(styleMatch[1], 10) : 1;
    const siblings = [...(node.parentElement?.children || [])].filter(n => n.matches(candidate));
    const idx = siblings.indexOf(node);
    const mk = (iconName, title, fn, disabled = false) => {
      const b = button("", fn, "ct-btn");
      b.title = title;
      b.setAttribute("aria-label", title);
      b.disabled = disabled;
      b.append(createIcon(iconName, 13));
      return b;
    };
    canvasBar.replaceChildren(
      mk("left", "빠른 폭 줄이기", () => change("set_style", {property: "grid-column", value: "span " + (curSpan - 1)}, node.dataset.partId), curSpan <= 1),
      el("span", curSpan + "열", "ct-span"),
      mk("right", "빠른 폭 늘리기", () => change("set_style", {property: "grid-column", value: "span " + (curSpan + 1)}, node.dataset.partId), curSpan >= cols),
      mk("up", "빠른 앞으로 이동", () => change("move", {other: siblings[idx - 1].dataset.partId, where: "before"}, node.dataset.partId), idx <= 0),
      mk("down", "빠른 뒤로 이동", () => change("move", {other: siblings[idx + 1].dataset.partId, where: "after"}, node.dataset.partId), idx < 0 || idx >= siblings.length - 1),
      mk("copy", "빠른 복제", () => change("duplicate", {}, node.dataset.partId)),
      mk("trash", "빠른 빼기", () => change("remove", {}, node.dataset.partId)),
    );
    canvasBar.hidden = false;
    const tagRect = tag.hidden ? null : tag.getBoundingClientRect();
    let topPos = rect.y - 36 >= 52 ? rect.y - 36 : Math.min(innerHeight - 40, rect.y + rect.height + 6);
    let leftPos = Math.max(8, Math.min(rect.x + rect.width - canvasBar.offsetWidth, innerWidth - (panel.hidden ? 16 : panel.offsetWidth + 24) - canvasBar.offsetWidth));
    if (tagRect && Math.abs(topPos - tagRect.top) < 30 && leftPos < tagRect.right + 8 && leftPos + canvasBar.offsetWidth > tagRect.left - 8) {
      topPos = Math.min(innerHeight - 42, rect.y + rect.height + 6);
    }
    Object.assign(canvasBar.style, {top: topPos + "px", left: Math.max(8, leftPos) + "px"});
  }

  function paintMultiSelect() {
    multiBoxes.replaceChildren();
    if (!enabled || !draft || !multiSelect.size) {
      bulkBar.hidden = true;
      bulkBar.dataset.ids = "";
      return;
    }
    for (const node of multiSelect) {
      if (!node.isConnected) { multiSelect.delete(node); continue; }
      const r = rectOf(node);
      const outline = el("div", undefined, "multi-box");
      place(outline, r);
      multiBoxes.append(outline);
    }
    if (!multiSelect.size) {
      bulkBar.hidden = true;
      bulkBar.dataset.ids = "";
      return;
    }
    const cols = config.layout?.columns || 4;
    const ids = [...multiSelect].map(n => n.dataset.partId);
    const idKey = ids.join(",") + "|" + cols;
    if (bulkBar.dataset.ids !== idKey) {
      bulkBar.dataset.ids = idKey;
      bulkBar.replaceChildren(
        el("strong", ids.length + "개 선택됨"),
        button("1열", () => applyBatch("set_style", ids, {property: "grid-column", value: "span 1"})),
        button("2열", () => applyBatch("set_style", ids, {property: "grid-column", value: "span " + Math.min(2, cols)})),
        button("전체", () => applyBatch("set_style", ids, {property: "grid-column", value: "span " + cols})),
        button("색·글자 초기화", () => applyBatch("reset_style", ids)),
        button("선택 빼기", () => applyBatch("remove", ids, {include_children: true}), "bulk-danger"),
        button("해제", () => { clearMultiSelect(); paint(); }),
      );
    }
    bulkBar.hidden = false;
  }

  function paint() {
    panel.hidden = !enabled || collapsed;
    host.toggleAttribute("data-docked", enabled && draft && !narrow.matches);
    host.toggleAttribute("data-sheet", !panel.hidden && narrow.matches);
    panel.classList.toggle("left", side === "left");
    editor.classList.toggle("panel-left", !panel.hidden && side === "left" && !narrow.matches);
    ideas.launcher.hidden = !enabled || !collapsed || !ideas.rail.hidden;
    showPanel.hidden = !enabled || !collapsed;
    showPanel.textContent = !draft && (savedPreviews.length || notes.some(note => note.preview))
      ? "메모·미리보기 보기" : "메모 보기";
    const node = enabled && (hover || selected);
    box.hidden = tag.hidden = !node;
    resizeHandle.hidden = !(draft && enabled && selected && node === selected && !narrow.matches && !multiSelect.size);
    pins.replaceChildren();
    if (node) {
      const rect = rectOf(node);
      place(box, rect);
      box.classList.toggle("chosen", node === selected);
      tag.textContent = nameOf(node) + " · " + slotOf(node);
      const panelRect = panel.hidden ? null : panel.getBoundingClientRect();
      const beside = panelRect && !narrow.matches;
      const left = beside && side === "left" ? panelRect.right + 8 : 8;
      const right = beside && side === "right" ? panelRect.left - 8 : innerWidth - 8;
      const topSheet = panelRect && narrow.matches && panel.classList.contains("sheet-top");
      const top = topSheet ? panelRect.bottom + 4 : (enabled && draft && !narrow.matches ? 52 : 4);
      const bottom = panelRect && narrow.matches && !topSheet ? panelRect.top : innerHeight;
      tag.style.maxWidth = (right - left) + "px";
      tag.style.left = Math.max(left, Math.min(rect.x, right - tag.offsetWidth)) + "px";
      tag.style.top = Math.max(top, Math.min(rect.y - tag.offsetHeight - 4,
        bottom - tag.offsetHeight - 4)) + "px";
      if (node === selected) paintCanvasToolbar(node, rect);
      else canvasBar.hidden = true;
    } else {
      canvasBar.hidden = true;
    }
    paintMultiSelect();
    studio.paintGrid();
    positionToast();
    if (!enabled) return;
    const groups = new Map();
    for (const note of notes) {
      const part = draft ? partById(note.part_id) : query(note.path);
      if (!part) continue;
      const rect = rectOf(part);
      if (rect.y + rect.height < 0 || rect.y > innerHeight) continue;
      const labels = groups.get(part) || [];
      labels.push(note.id.slice(1));
      groups.set(part, labels);
    }
    for (const [part, labels] of groups) {
      const rect = rectOf(part);
      const pin = el("span", labels.join("·"), "pin");
      pin.style.left = Math.max(0, rect.x + 4) + "px";
      pin.style.top = Math.max(0, rect.y + 4) + "px";
      pin.setAttribute("aria-label", "메모 " + labels.join(", "));
      pins.append(pin);
    }
  }

  async function select(node) {
    ideas.hide();
    const request = ++selectionRequest;
    if (node && node !== selected && !draft) chooseSide(node);
    panel.classList.remove("sheet-top");
    selected = node;
    collapsed = !node;
    hover = null;
    details = null;
    original = node && !draft ? previews.get(node)?.original || describe(node) : null;
    if (draft && node) {
      const info = await api("part", {id: node.dataset.partId});
      if (request !== selectionRequest) return;
      details = info;
    }
    if (request === selectionRequest) {
      drawPanel();
      paint();
      revealSelection();
      paint();
      if (draft && config.hasTable && node) tracePart(node.dataset.partId);
      else sourceTable.highlight(null);
    }
  }

  let traceSeq = 0;
  async function tracePart(partId, at) {
    if (!draft || !config.hasTable || !partId) {
      sourceTable.highlight(null);
      return;
    }
    const seq = ++traceSeq;
    try {
      const body = at === undefined ? {id: partId} : {id: partId, at};
      const result = await api("trace", body);
      if (seq === traceSeq) sourceTable.highlight(result);
    } catch {
      if (seq === traceSeq) sourceTable.highlight(null);
    }
  }

  function clearFilters(restoreDom = true) {
    ++viewSeq;
    if (restoreDom && filterOriginals.size) {
      for (const [pid, html] of filterOriginals) {
        const cur = partById(pid);
        if (cur && !cur.querySelector("select[data-filter-column]")) {
          const tmp = document.createElement("template");
          tmp.innerHTML = html;
          if (tmp.content.firstElementChild) cur.replaceWith(tmp.content.firstElementChild);
        }
      }
      for (const sel of document.querySelectorAll('select[data-filter-role="category"]')) sel.value = "";
      for (const sel of document.querySelectorAll('select[data-filter-role="start"]')) sel.selectedIndex = 0;
      for (const sel of document.querySelectorAll('select[data-filter-role="end"]')) sel.selectedIndex = Math.max(0, sel.options.length - 1);
    }
    for (const note of document.querySelectorAll("[data-dm-view-note]")) note.remove();
    filterActive = false;
    filterOriginals.clear();
    filterBanner.hidden = true;
    filterBanner.replaceChildren();
    paint();
  }

  function collectActiveFilters() {
    const filters = [];
    const labels = [];
    for (const sel of document.querySelectorAll('select[data-filter-role="category"]')) {
      const val = sel.value;
      if (val !== "") {
        filters.push({table: sel.dataset.filterTable, column: sel.dataset.filterColumn, in: [val]});
        const lbl = sel.closest("label")?.firstChild?.textContent?.trim() || sel.dataset.filterColumn;
        labels.push(lbl + " " + val);
      }
    }
    const startSelects = [...document.querySelectorAll('select[data-filter-role="start"]')];
    for (const sSel of startSelects) {
      const part = sSel.closest("[data-part-id]");
      const eSel = part?.querySelector(
        'select[data-filter-role="end"][data-filter-table="' + CSS.escape(sSel.dataset.filterTable) +
        '"][data-filter-column="' + CSS.escape(sSel.dataset.filterColumn) + '"]'
      );
      if (!eSel || !sSel.options.length) continue;
      const iStart = sSel.selectedIndex;
      const iEnd = eSel.selectedIndex;
      if (iStart > 0 || iEnd < eSel.options.length - 1) {
        const lo = Math.min(iStart, iEnd);
        const hi = Math.max(iStart, iEnd);
        const values = [...sSel.options].slice(lo, hi + 1).map(o => o.value);
        filters.push({table: sSel.dataset.filterTable, column: sSel.dataset.filterColumn, in: values});
        labels.push(sSel.options[lo].value + "~" + sSel.options[hi].value);
      }
    }
    return {filters, labels};
  }

  let viewSeq = 0;
  async function applyFilterView() {
    const {filters, labels} = collectActiveFilters();
    if (!filters.length) {
      clearFilters(true);
      return;
    }
    const seq = ++viewSeq;
    // Capture clean original HTML once, skipping filter-control parts so selects never reset.
    if (!filterOriginals.size) {
      for (const node of document.querySelectorAll("[data-part-id]")) {
        if (node.querySelector("select[data-filter-column]")) continue;
        filterOriginals.set(node.dataset.partId, node.outerHTML);
      }
    }
    filterActive = true;
    try {
      const res = await api("view", {filters});
      if (seq !== viewSeq) return;
      // Atomically restore clean non-filter parts and apply the new filtered view.
      for (const [pid, html] of filterOriginals) {
        const cur = partById(pid);
        if (cur && !cur.querySelector("select[data-filter-column]")) {
          const tmp = document.createElement("template");
          tmp.innerHTML = html;
          if (tmp.content.firstElementChild) cur.replaceWith(tmp.content.firstElementChild);
        }
      }
      for (const note of document.querySelectorAll("[data-dm-view-note]")) note.remove();
      for (const [pid, html] of Object.entries(res.parts || {})) {
        const cur = partById(pid);
        if (!cur || cur.querySelector("select[data-filter-column]")) continue;
        const tmp = document.createElement("template");
        tmp.innerHTML = html;
        if (tmp.content.firstElementChild) cur.replaceWith(tmp.content.firstElementChild);
      }
      for (const [pid, text] of Object.entries(res.skipped || {})) {
        const cur = partById(pid);
        if (!cur) continue;
        const p = document.createElement("p");
        p.className = "dm-filter-note";
        p.dataset.dmViewNote = "true";
        p.textContent = text;
        cur.append(p);
      }
      for (const [pid, text] of Object.entries(res.errors || {})) {
        const cur = partById(pid);
        if (!cur) continue;
        const p = document.createElement("p");
        p.className = "dm-filter-error";
        p.dataset.dmViewNote = "true";
        p.textContent = text;
        cur.append(p);
      }
      filterBanner.replaceChildren(
        el("span", labels.join(" · ") + "만 보는 중"),
        button("필터 끄기", () => clearFilters(true)),
      );
      filterBanner.hidden = false;
      paint();
    } catch (error) {
      if (seq === viewSeq) {
        clearFilters(true);
        message(error.message || "필터를 적용하지 못했어요.");
      }
    }
  }

  function section(label) {
    const block = el("section");
    block.append(el("h3", label));
    panel.append(block);
    return block;
  }

  function toolRow(parent, items) {
    const row = el("div", undefined, "tools");
    row.append(...items);
    parent.append(row);
  }

  async function runChange(action, args, id = selected?.dataset.partId, noticeOverride) {
    if (filterActive) {
      message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요.");
      return;
    }
    if (mutating) return;
    mutating = true;
    const reqAtStart = selectionRequest;
    try {
      const payload = (action === "layout" || action === "theme" || action === "rebind") ? args
        : action === "connect" ? {id, ...args} : {id, args};
      const result = await api(action, payload);
      if (result.version === version) {
        message("이미 같은 내용이에요.");
        return;
      }
      const notice = noticeOverride || (action === "layout"
        ? (result.swaps?.length ? "새 배치와 부품 변경을 함께 적용했어요." : "새 배치를 적용했어요.")
        : action === "theme" ? "‘" + result.name + "’ 테마를 적용했어요."
        : action === "rebind" ? "원본 표를 고치고 부품 " + (result.changed?.length || 0) + "개를 다시 계산했어요."
        : action === "set_data" ? "‘" + result.name + "’ 데이터를 반영했어요."
        : action === "connect" ? "필터 연결을 바꿨어요."
        : "‘" + result.name + "’ 부품을 편집했어요. 나머지 " + result.count + "개 부품은 그대로예요.");
      const desiredId = (selectionRequest !== reqAtStart)
        ? (selected?.dataset.partId || null) : result.selected;
      if (draft && result.sync) {
        await applyLiveSync(result.sync, desiredId, {text: notice, undo: true});
      } else reload(desiredId, {text: notice, undo: true});
    } finally { mutating = false; }
  }

  function change(action, args, id = selected?.dataset.partId, noticeOverride, options = {}) {
    if (options.queue) {
      const job = mutationTail.then(() => runChange(action, args, id, noticeOverride));
      mutationTail = job.catch(() => {});
      return job;
    }
    const job = runChange(action, args, id, noticeOverride);
    mutationTail = job.catch(() => {});
    return job;
  }

  async function commitSingleField(partId, fieldName, rawVal, currentValues) {
    if (fieldName === "value") {
      const trimmed = String(rawVal ?? "").trim();
      let parsed = null;
      if (trimmed !== "" && trimmed !== "값 없음" && trimmed !== "-" && trimmed !== "—") {
        const res = parseStrictNumber(trimmed);
        if (!res.ok) throw new Error("현재 값은 숫자로 입력해 주세요.");
        parsed = res.value;
      }
      return change("set_data", {values: {...currentValues, value: parsed}}, partId);
    }
    if (fieldName === "unit") {
      return change("set_data", {values: {...currentValues, unit: String(rawVal ?? "").trim()}}, partId);
    }
    return change("set_field", {field: fieldName, value: rawVal}, partId);
  }

  async function resolveMismatch(partId, mode) {
    const partInfo = await api("part", {id: partId});
    if (mode === "stored") {
      return change("set_data", {values: partInfo.values, force: true}, partId, "저장된 데이터 기준으로 화면 표시를 맞췄어요.");
    }
    const nextValues = {...partInfo.values};
    const rawVal = String(partInfo.fields?.value ?? "").trim();
    if (rawVal === "" || rawVal === "값 없음" || rawVal === "-" || rawVal === "—") {
      nextValues.value = null;
    } else {
      const res = parseStrictNumber(rawVal);
      if (!res.ok) throw new Error("표시된 값이 숫자가 아니어서 저장값으로 맞출 수만 있어요.");
      nextValues.value = res.value;
    }
    if (partInfo.fields?.unit !== undefined) {
      nextValues.unit = String(partInfo.fields.unit).trim();
    }
    return change("set_data", {values: nextValues, force: true}, partId, "표시된 값으로 저장 데이터를 맞췄어요.");
  }

  async function resolveStale(partId, keep) {
    const text = keep ? (await api("part", {id: partId})).fields.delta : "";
    return change("set_field", {field: "delta", value: text}, partId,
      keep ? "비교 문구를 그대로 두기로 했어요." : "비교 문구를 지웠어요.");
  }

  async function applyBatch(op, ids, args = {}) {
    if (filterActive) { message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요."); return; }
    if (!draft || mutating || !ids.length) return;
    mutating = true;
    const reqAtStart = selectionRequest;
    try {
      const result = await api("batch", {op, ids, args});
      if (result.version === version) {
        message("이미 같은 내용이에요.");
        return;
      }
      const label = op === "remove" ? ids.length + "개 부품을 뺐어요." : ids.length + "개 부품을 한 번에 편집했어요.";
      const desiredId = (selectionRequest !== reqAtStart) ? (selected?.dataset.partId || null) : result.selected;
      if (result.sync) await applyLiveSync(result.sync, desiredId, {text: label, undo: true});
      else reload(desiredId, {text: label, undo: true});
    } finally { mutating = false; }
  }

  async function applyAutofix() {
    if (!draft || mutating) return {fixed: 0};
    mutating = true;
    try {
      const result = await api("autofix", {});
      if (result.fixed > 0 && result.sync) {
        await applyLiveSync(result.sync, selected?.dataset.partId, {
          text: "품질 항목 " + result.fixed + "건을 자동 보정했어요.", undo: true
        });
      }
      return result;
    } finally { mutating = false; }
  }

  async function jumpTo(index, label) {
    if (!draft || mutating) return;
    mutating = true;
    try {
      const result = await api("jump", {index});
      if (result.sync) await applyLiveSync(result.sync, selected?.dataset.partId, {text: "‘" + label + "’ 상태로 이동했어요."});
      else reload(selected?.dataset.partId, {text: "‘" + label + "’ 상태로 이동했어요."});
    } finally { mutating = false; }
  }

  function timeline(action) {
    if (!draft) return Promise.resolve();
    const job = mutationTail.then(async () => {
      if (mutating) return;
      mutating = true;
      try {
        const result = await api(action);
        const text = action === "undo" ? "마지막 작업을 되돌렸어요." : "작업을 다시 적용했어요.";
        if (result.sync) await applyLiveSync(result.sync, selected?.dataset.partId, {text});
        else reload(selected?.dataset.partId, {text});
      } finally { mutating = false; }
    });
    mutationTail = job.catch(() => {});
    return job;
  }

  function variants(block, options, apply, current) {
    const warning = el("div");
    block.append(warning);
    for (const variant of options) {
      const item = button(variant.label || variant.name, async () => {
        warning.replaceChildren();
        if (!variant.warn) return apply(variant.id, variant.kind);
        const [otherKind, otherVariant] = variant.warn.instead.includes("/") ?
          variant.warn.instead.split("/") : [variant.kind, variant.warn.instead];
        const alternative = options.find(option => option.id === otherVariant && option.kind === otherKind);
        const definition = alternative || (otherKind ?
          (await api("catalog"))[otherKind].variants.find(option => option.id === otherVariant) : undefined);
        warning.append(el("p", variant.warn.why + " · 대신 " + (definition?.name || otherVariant)));
        toolRow(warning, [button("대안으로 바꾸기", () => apply(otherVariant, otherKind)),
          button("그래도 넣기", () => apply(variant.id, variant.kind, true))]);
        warning.scrollIntoView({block: "nearest"});
        warning.querySelector("button")?.focus();
      }, "variant");
      item.setAttribute("aria-pressed", String(variant.id === current));
      item.setAttribute("aria-label", variant.label || variant.name);
      if (variant.when) {
        item.append(el("span", variant.when, "variant-when"));
        item.setAttribute("aria-description", variant.when);
      }
      if (variant.html) {
        const preview = el("iframe", undefined, "variant-frame");
        preview.title = variant.name + " 미리보기";
        preview.tabIndex = -1;
        preview.setAttribute("aria-hidden", "true");
        preview.setAttribute("sandbox", "allow-same-origin");
        preview.addEventListener("load", () => {
          const body = preview.contentDocument.body;
          const resize = () => {
            preview.style.height = Math.ceil(body.getBoundingClientRect().bottom + 5) + "px";
          };
          const observer = new ResizeObserver(() => {
            if (preview.isConnected) resize();
            else observer.disconnect();
          });
          observer.observe(body);
          resize();
        }, {once: true});
        preview.srcdoc = "<!doctype html><html lang='ko'><meta charset='utf-8'><meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\"><style>" +
          config.partsCSS + "\nbody{margin:2px;zoom:.65}.dm-part{grid-column:auto!important;min-height:0!important}</style>" + variant.html;
        item.append(preview);
      }
      block.append(item);
    }
  }

  function labeled(block, label, input) {
    const row = el("label", label);
    row.append(input);
    block.append(row);
    return input;
  }

  function input(block, label, type, value, set, attrs = {}) {
    const node = el("input");
    node.type = type;
    node.autocomplete = "off";
    Object.assign(node, attrs);
    node.value = value;
    labeled(block, label, node);
    node.addEventListener("change", () => Promise.resolve(set(node.value)).catch(error => message(error.message)));
    return node;
  }

  const fieldNames = {title: "제목", value: "값", unit: "단위", delta: "변화", asof: "기준 시각과 안내"};
  const sizes = [
    ["grid-column", "가로 칸 수", "number", "1", 1, 99, "span "],
    ["grid-row", "세로 칸 수", "number", "1", 1, 99, "span "],
    ["min-height", "최소 높이", "number", "", 0, 9999, "", "px"],
    ["font-size", "글자 크기", "number", "", 8, 99, "", "px"],
    ["color", "글자 색", "color", "#1c2930"],
    ["background", "바탕 색", "color", "#ffffff"],
    ["--dm-accent", "강조 색", "color", "#12766c"],
  ];

  function sizeControls(block, style, apply, list) {
    for (const [prop, label, type, fallback, min, max, prefix = "", suffix = ""] of list) {
      const current = style.getPropertyValue(prop).trim();
      const value = current ? current.slice(prefix.length, suffix ? -suffix.length : undefined) : fallback;
      const attrs = type === "number" ? {min, max, step: 1} : {};
      const field = input(block, label, type, value, value => apply(prop, value ? prefix + value + suffix : ""), attrs);
      if (current && !["grid-column", "grid-row"].includes(prop)) {
        const row = field.parentElement;
        row.classList.add("has-reset");
        const resetBtn = button("초기화", () => apply(prop, ""), "mini-reset");
        resetBtn.setAttribute("aria-label", label + " 초기화");
        row.append(resetBtn);
      }
    }
  }

  async function catalogPicker(block, callback, thumbnails = false) {
    const catalog = await api("catalog");
    const choose = el("select");
    for (const [id, kind] of Object.entries(catalog)) {
      const option = el("option", kind.name);
      option.value = id;
      choose.append(option);
    }
    labeled(block, "부품 종류", choose);
    const list = el("div");
    block.append(list);
    let request = 0;
    async function draw() {
      const seq = ++request;
      const kind = choose.value;
      const options = thumbnails ? await api("variants", {kind}) : catalog[kind].variants;
      if (seq !== request) return;
      list.replaceChildren();
      variants(list, options.map(v => ({...v, kind})), (variant, target, override) => callback(target || kind, variant, override));
    }
    choose.addEventListener("change", () => draw().catch(error => message(error.message)));
    await draw();
  }

  function crossPicker(block, info, node) {
    const choose = el("select");
    choose.setAttribute("aria-label", "바꿀 부품 종류");
    const first = el("option", "바꿀 부품을 고르세요");
    first.value = "";
    choose.append(first);
    for (const choice of info.cross) {
      const option = el("option", choice.name);
      option.value = choice.kind;
      choose.append(option);
    }
    labeled(block, "바꿀 부품 종류", choose);
    const list = el("div");
    block.append(list);
    let request = 0;
    choose.addEventListener("change", async () => {
      const seq = ++request;
      list.replaceChildren();
      const target = info.cross.find(item => item.kind === choose.value);
      if (!target) return;
      if (target.reason) {
        list.append(el("p", target.reason));
        return;
      }
      try {
        const options = await api("cross-variants", {id: node.dataset.partId, kind: target.kind});
        if (seq !== request) return;
        variants(list, options, (variant, kind, override) => change("swap", {variant, kind: kind || target.kind, override}));
      } catch (error) { message(error.message); }
    });
  }

  async function insertPicker(block) {
    const query = el("input");
    query.type = "search";
    query.autocomplete = "off";
    query.placeholder = "예: 동그란 그래프…";
    labeled(block, "부품이나 쓰임새 검색", query);
    const results = el("div");
    const all = el("div");
    block.append(results, all);
    let request = 0;
    let timer;
    query.addEventListener("input", () => {
      const seq = ++request;
      clearTimeout(timer);
      const word = query.value.trim();
      all.hidden = Boolean(word);
      results.replaceChildren();
      if (!word) return;
      timer = setTimeout(async () => {
        try {
          const found = await api("search", {query: word});
          if (seq !== request) return;
          if (!found.length) {
            results.append(el("p", "맞는 부품을 찾지 못했어요. 다른 말로 찾아보세요."));
            return;
          }
          variants(results, found.map(v => ({...v, label: [v.match, v.term, v.name].filter(Boolean).join(" · ")})),
            (variant, kind, override) => change("add", {kind, variant, override}));
        } catch (error) { message(error.message); }
      }, 160);
    });
    query.focus();
    await catalogPicker(all, (kind, variant, override) => change("add", {kind, variant, override}), true);
  }

  function recommend(node, info) {
    const block = el("div", undefined, "recommend");
    panel.append(block);
    ideas.forNode(node).then(data => {
      if (!data || !block.isConnected) return;
      block.append(el("strong", "데이터 분석"), el("p", data.summary));
      if (data.axis) block.append(el("p", data.axis.join(" → ")));
      if (data.columns?.length) block.append(el("p", data.columns.join(" · ")));
      if (!data.suggestions.length) {
        block.append(el("p", "근거가 부족해 부품 추천을 보류합니다."));
        return;
      }
      for (const suggestion of data.suggestions) {
        if (info?.kindID === suggestion.kind) {
          block.append(el("p", suggestion.name + " 유지 추천"));
          continue;
        }
        if (draft && !info.cross.some(c => c.kind === suggestion.kind && !c.reason)) continue;
        block.append(button(suggestion.name + (draft ? " 미리보기" : " 메모 초안"), () => {
          if (draft) {
            const picker = panel.querySelector('select[aria-label="바꿀 부품 종류"]');
            picker.value = suggestion.kind;
            picker.dispatchEvent(new Event("change"));
            picker.scrollIntoView({block: "start"});
          } else {
            const text = panel.querySelector("textarea");
            text.value += (text.value ? "\n" : "") + "이 영역의 기존 데이터를 " + suggestion.name +
              "로 표시해 주세요. 단위와 결측값을 유지해 주세요.";
            text.focus();
          }
        }));
      }
    }).catch(() => { block.textContent = "데이터를 읽지 못했어요."; });
  }

  function draftPanel(node) {
    const info = details;
    const jumpBar = el("div", undefined, "panel-tabs");
    const addJump = (label, key) => jumpBar.append(button(label, () => {
      panel.querySelector('[data-sec="' + key + '"]')?.scrollIntoView({block: "start", behavior: "smooth"});
    }));
    addJump("모양", "shape");
    if (info.shape !== "none" && info.values) addJump("데이터", "data");
    addJump("글자·색", "style");
    addJump("메모", "memo");
    panel.append(jumpBar);
    panel.append(el("p", info.kind + " · " + slotOf(node)));
    recommend(node, info);
    const word = info.word;
    const termBox = el("details", undefined, "term-details");
    termBox.append(el("summary", "이 부품 알아보기 · 이 부품의 이름: " + word.name));
    if (word.aliases.length) termBox.append(el("p", "같은 말: " + word.aliases.join(", ")));
    if (word.caution) termBox.append(el("p", word.caution));
    if (word.confusable.length) termBox.append(el("p", "헷갈리기 쉬운 말: " +
      word.confusable.map(item => item.name).join(", ")));
    panel.append(termBox);
    const outer = node.parentElement?.closest(candidate);
    if (outer) panel.append(button("바깥 부품 고르기", () => select(outer)));
    const isLiveFilterTarget = (info.kindID === "filter-bar" && info.variant === "controls") ||
      (info.kindID === "date-range" && info.variant === "dates");
    if (isLiveFilterTarget && config.hasTable) {
      const fSec = section("필터 연결");
      const curCtrl = info.values?.control || null;
      const expectedType = info.kindID === "filter-bar" ? "category" : "time";
      const fSel = el("select");
      fSel.setAttribute("aria-label", "연결할 열");
      const noneOpt = el("option", "연결 안 함");
      noneOpt.value = "";
      fSel.append(noneOpt);
      const fillOpts = (tblData) => {
        const list = tblData?.filterable?.[expectedType] || [];
        fSel.replaceChildren(noneOpt);
        for (const entry of list) {
          const opt = el("option", entry.table_name + " · " + entry.column_name);
          opt.value = entry.table + "::" + entry.column;
          if (curCtrl && curCtrl.table === entry.table && curCtrl.column === entry.column) opt.selected = true;
          fSel.append(opt);
        }
        if (!list.length) {
          fSec.append(el("p", expectedType === "time"
            ? "시간 순서가 확인된 열이 없어 연결할 수 없어요."
            : "연결할 구분 열이 없어요.", "data-hint"));
        }
      };
      fSel.addEventListener("change", () => {
        if (!fSel.value) {
          change("connect", {table: null, column: null}, node.dataset.partId).catch(e => message(e.message));
          return;
        }
        const [tbl, col] = fSel.value.split("::");
        change("connect", {table: tbl, column: col}, node.dataset.partId).catch(e => message(e.message));
      });
      labeled(fSec, "연결할 열", fSel);
      api("table").then(fillOpts).catch(() => {});
    } else if (["filter-bar", "date-range", "search", "tabs"].includes(info.kindID)) {
      const fSec = section("필터");
      fSec.append(el("p", "시안에서는 움직이지 않아요.", "data-hint"));
    }
    const shapeSec = section("모양 바꾸기");
    shapeSec.dataset.sec = "shape";
    variants(shapeSec, info.variants,
      (variant, kind, override) => change("swap", {variant, kind, override}), info.variant);
    if (info.cross.length) crossPicker(section("다른 부품으로 바꾸기"), info, node);
    if (info.shape !== "none" && info.values) {
      const dataSec = section("데이터 편집");
      dataSec.dataset.sec = "data";
      if (info.formula) {
        dataSec.append(
          el("p", "계산식 · " + info.formula, "data-hint data-formula"),
          el("p", "표의 한 칸에서 온 값은 여기서 고치면 원본 표와 연결된 부품이 함께 바뀌어요."),
          button("이 부품만 따로 쓰기", () => change("detach", {}, node.dataset.partId,
            "원본 표와 연결을 끊었어요. 표를 고쳐도 이 부품은 바뀌지 않아요."), "data-detach"));
      } else if (info.values.detached) {
        dataSec.append(el("p", "원본 표와 연결을 끊은 값이에요.", "data-hint"));
      }
      renderDataEditor({
        container: dataSec,
        info,
        el,
        button,
        onApply: payload => change("set_data", payload, node.dataset.partId),
        onNoChange: () => message("이미 같은 내용이에요."),
        onFocusItem: info.formula ? (at => tracePart(node.dataset.partId, at === null ? undefined : at)) : undefined,
      });
    }
    const words = section("글자");
    words.dataset.sec = "style";
    for (const [field, value] of Object.entries(info.fields)) {
      const isSingleNumeric = info.shape === "single" && (field === "value" || field === "unit");
      input(words, fieldNames[field] || "추가 글자", "text", value,
        value => isSingleNumeric
          ? commitSingleField(node.dataset.partId, field, value, info.values)
          : change("set_field", {field, value}));
    }
    const styleBlock = section("크기·색");
    const contrast = studio.contrastReport(getComputedStyle(node).color, node);
    if (contrast) {
      const pill = el("p", "대비 " + contrast.formatted + " · " +
        (contrast.ok ? contrast.level : "부족 (4.5:1 권장)"),
        "contrast-pill " + (contrast.ok ? "ok" : "warn"));
      styleBlock.append(pill);
    }
    sizeControls(styleBlock, node.style, (property, value) => change("set_style", {property, value}), sizes);
    const move = section("옮기기");
    const index = info.siblings.indexOf(node.dataset.partId);
    const prev = button("앞으로", () => change("move", {other: info.siblings[index - 1], where: "before"}));
    const next = button("뒤로", () => change("move", {other: info.siblings[index + 1], where: "after"}));
    prev.disabled = index < 1;
    next.disabled = index >= info.siblings.length - 1;
    toolRow(move, [prev, next]);
    move.append(el("p", "부품을 끌거나 Shift+클릭으로 여러 부품을 한 번에 선택할 수 있어요."));
    const insert = el("div");
    const confirmation = el("div");
    const remove = button("빼기", () => {
      if (!info.children.length) return change("remove");
      remove.hidden = true;
      confirmation.append(el("p", "안에 든 부품 " + info.children.length +
        "개도 같이 빠져요: " + info.children.join(", ")));
      toolRow(confirmation, [
        button("빼기", () => change("remove", {include_children: true})),
        button("취소", () => {
          confirmation.replaceChildren();
          remove.hidden = false;
          remove.focus();
        }),
      ]);
      confirmation.scrollIntoView({block: "nearest"});
      confirmation.querySelector("button:last-child").focus();
    });
    toolRow(panel, [button("복제", () => change("duplicate")), remove,
      button("옆에 부품 넣기", async () => {
        insert.replaceChildren();
        await insertPicker(insert);
      })]);
    panel.append(confirmation, insert);
  }

  function resetPreview(node, entry) {
    entry.host?.remove();
    entry.host = null;
    if (entry.oldStyle === null) node.removeAttribute("style");
    else node.setAttribute("style", entry.oldStyle);
  }

  async function preview(node, info, patch) {
    const current = applyPreview(node, info, patch);
    const {html, ...request} = current;
    await api("preview", {element: info, preview: request});
  }

  function applyPreview(node, originalInfo, patch) {
    const entry = previews.get(node) || {original: originalInfo,
      oldStyle: node.getAttribute("style"), patch: {style: {}}};
    entry.patch = {...entry.patch, ...patch, style: {...entry.patch.style, ...patch.style}};
    resetPreview(node, entry);
    if (entry.patch.html || entry.patch.text !== undefined) {
      const replacement = document.createElement("dashboard-maker-preview");
      const style = getComputedStyle(node);
      replacement.style.cssText = "display:" + (style.display === "none" ? "block" : style.display) +
        ";grid-area:" + style.gridArea + ";margin:" + style.margin + ";min-width:0";
      node.before(replacement);
      entry.host = replacement;
      const root = replacement.attachShadow({mode: "open"});
      root.append(el("style", config.partsCSS.replace(":root", ":host")));
      if (entry.patch.html) {
        const template = document.createElement("template");
        template.innerHTML = entry.patch.html;
        root.append(template.content);
      } else {
        root.append(el("div", entry.patch.text, "dm-part"));
      }
      node.style.display = "none";
    }
    const visible = entry.host?.shadowRoot.querySelector(".dm-part") || node;
    for (const [prop, value] of Object.entries(entry.patch.style)) visible.style.setProperty(prop, value);
    previews.set(node, entry);
    paint();
    return entry.patch;
  }

  function foreignPanel(node) {
    const info = original;
    panel.append(el("p", info.slot), el("p", "미리보기예요. 실제 적용은 Claude가 코드를 찾아서 해요."));
    recommend(node);
    const parent = pick(node.parentElement);
    const inner = [...node.querySelectorAll("*")].find(item => item !== node && pick(item) === item && item.getClientRects().length);
    const up = button("바깥 고르기", () => select(parent));
    const down = button("안쪽 고르기", () => select(inner));
    up.disabled = !parent;
    down.disabled = !inner;
    toolRow(panel, [up, down]);
    const current = previews.get(node)?.patch;
    input(section("글자"), "보이는 글자", "text", current?.text ?? info.text,
      text => preview(node, info, {text, html: "", kind: undefined, variant: undefined}));
    const surface = visibleNode(node).shadowRoot?.querySelector(".dm-part") || node;
    sizeControls(section("크기·색"), surface.style,
      (prop, value) => preview(node, info, {style: {[prop]: value}}),
      sizes.filter(([prop]) => ["min-height", "font-size", "color", "background"].includes(prop)));
    const shapes = section("모양 바꾸기");
    shapes.append(button("바꿔 볼 모양 고르기", async () => {
      shapes.querySelector("button").remove();
      await catalogPicker(shapes, async (kind, variant) => {
        const result = await api("render", {kind, variant, name: info.name, slot: info.slot});
        await preview(node, info, {html: result.html, kind, variant, text: undefined});
      }, true);
    }));
  }

  function drawNotes() {
    let block = panel.querySelector(".notes");
    if (!block) {
      block = section("열려 있는 메모");
      block.className = "notes";
    }
    block.replaceChildren(el("h3", "열려 있는 메모"));
    for (const note of notes) {
      const item = button(note.id.slice(1) + ". " + note.name + " · " + note.request, async () => {
        const node = draft ? partById(note.part_id) : query(note.path);
        if (!node) return message("이 화면에서 메모가 달린 부품을 찾지 못했어요.");
        visibleNode(node).scrollIntoView({block: "center"});
        await select(node);
      });
      toolRow(block, [item]);
    }
    if (!notes.length) block.append(el("p", "열려 있는 메모가 없어요."));
    if (!draft && (savedPreviews.length || notes.some(note => note.preview))) {
      block.append(button("저장한 미리보기 다시 보기", () => {
        const byPath = new Map([...notes, ...savedPreviews].filter(item => item.preview)
          .map(item => [item.path, item]));
        for (const item of byPath.values()) {
          const node = query(item.path);
          if (node) applyPreview(node, previews.get(node)?.original || describe(node), item.preview);
        }
      }));
    }
  }

  function syncUndoRedo() {
    for (const btn of panel.querySelectorAll(".undo-btn")) btn.disabled = !historyState.undo;
    for (const btn of panel.querySelectorAll(".redo-btn")) btn.disabled = !historyState.redo;
  }

  function drawHistory(container = panel) {
    if (!draft) return;
    let block = container.querySelector(".history");
    const wasOpen = block?.open || false;
    if (!block) {
      block = el("details", undefined, "history");
      container.append(block);
    }
    const items = historyState.history || [];
    const total = Math.max(1, items.length);
    const current = Math.min(historyState.index + 1, total);
    block.open = wasOpen;
    block.replaceChildren(el("summary", "편집 이력 · " + current + "/" + total));
    if (!items.length) {
      block.append(el("p", "아직 기록된 편집이 없어요."));
      return;
    }
    const list = el("div", undefined, "history-list");
    for (const step of items) {
      const btn = button((step.index + 1) + ". " + step.label, () => jumpTo(step.index, step.label), "history-item");
      if (step.current) {
        btn.setAttribute("aria-current", "step");
        btn.disabled = true;
      }
      list.append(btn);
    }
    block.append(list);
  }

  function drawOutline(container) {
    const nodes = [...document.querySelectorAll(candidate)].filter(node => node.getClientRects().length);
    const block = el("details", undefined, "outline");
    block.append(el("summary", "부품 목록 · " + nodes.length + "개"));
    const list = el("div", undefined, "outline-list");
    for (const node of nodes) {
      const item = button("", async () => {
        node.scrollIntoView({block: "center"});
        await select(node);
      }, "outline-item");
      item.append(el("strong", nameOf(node)), el("small", slotOf(node)));
      list.append(item);
    }
    block.append(list);
    container.append(block);
  }

  function drawPanel() {
    const heading = el("div", undefined, "panel-heading");
    const actions = el("div", undefined, "panel-actions");
    if (!draft) {
      const label = () => side === "right" ? "패널을 왼쪽으로" : "패널을 오른쪽으로";
      const relocate = button(label(), () => {
        side = side === "right" ? "left" : "right";
        relocate.textContent = label();
        paint();
      }, "close relocate");
      actions.append(relocate);
    }
    actions.append(button("접기", () => select(null), "close"));
    const node = selected;
    heading.append(el("h2", node ? (draft ? nameOf(node) : original.name) : "부품 편집"), actions);
    panel.replaceChildren(heading);
    if (!node) {
      studio.renderQuickBar(panel);
      panel.append(el("p", "화면에서 바꿀 부품을 골라 주세요."));
      if (draft) studio.renderThemeSection(panel);
      drawOutline(panel);
      if (draft) drawHistory(panel);
      drawNotes();
      return;
    }
    if (draft) {
      if (!details) return;
      draftPanel(node);
      const undoBtn = button("실행 취소", () => timeline("undo"), "undo-btn");
      const redoBtn = button("다시 실행", () => timeline("redo"), "redo-btn");
      toolRow(panel, [undoBtn, redoBtn]);
      syncUndoRedo();
      drawHistory(panel);
    } else {
      foreignPanel(node);
    }
    const memo = section("메모");
    memo.dataset.sec = "memo";
    const text = labeled(memo, "요청 내용", el("textarea"));
    const saveMemoBtn = button("이 부품에 메모 남기기", async () => {
      const request = text.value.trim();
      const visible = visibleNode(node);
      const rect = rectOf(node);
      if (!draft && (rect.y >= innerHeight || rect.y + rect.height <= 0)) {
        visible.scrollIntoView({block: "center", behavior: "instant"});
      }
      const info = draft ? null : {...original, rect: rectOf(node),
        viewport: {width: innerWidth, height: innerHeight}, slot: slotOf(node)};
      let note;
      if (!draft) host.style.setProperty("visibility", "hidden", "important");
      try {
        note = await api("note", draft ? {id: node.dataset.partId, request, slot: slotOf(node)} :
          {element: {...info, react: await dmReactSource.resolve(info.react)}, request,
            preview: previews.get(node)?.patch, capture: rectOf(node)});
      } finally {
        host.style.removeProperty("visibility");
      }
      text.value = "";
      notes.push(note);
      drawNotes();
      paint();
      message("메모를 남겼어요.");
    });
    text.addEventListener("keydown", event => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        saveMemoBtn.click();
      }
    });
    memo.append(saveMemoBtn);
    drawNotes();
  }

  const ownEvent = event => event.composedPath().includes(host);
  function suppress(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  function clearDrag() {
    drag = null;
    dropLine.hidden = true;
    box.classList.remove("dragging");
    document.documentElement.style.userSelect = "";
  }

  function showDropLine(other, event) {
    if (!drag?.moved || !other || other === drag.node || drag.node.parentElement !== other.parentElement) {
      dropLine.hidden = true;
      return;
    }
    const rect = other.getBoundingClientRect();
    const horizontal = Math.abs(event.clientX - drag.x) > Math.abs(event.clientY - drag.y);
    const before = horizontal ? event.clientX < rect.x + rect.width / 2 : event.clientY < rect.y + rect.height / 2;
    dropLine.hidden = false;
    dropLine.classList.toggle("horizontal", !horizontal);
    if (horizontal) {
      Object.assign(dropLine.style, {
        left: (before ? rect.x - 2 : rect.right - 2) + "px",
        top: rect.y + "px",
        width: "4px",
        height: rect.height + "px",
      });
    } else {
      Object.assign(dropLine.style, {
        left: rect.x + "px",
        top: (before ? rect.y - 2 : rect.bottom - 2) + "px",
        width: rect.width + "px",
        height: "4px",
      });
    }
  }

  resizeHandle.addEventListener("pointerdown", event => {
    if (!draft || !enabled || !selected || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const main = selected.parentElement;
    const cols = config.layout?.columns || 4;
    const mainRect = main.getBoundingClientRect();
    const startRect = selected.getBoundingClientRect();
    const curSpanMatch = (selected.getAttribute("style") || "").match(/\bgrid-column\s*:\s*span\s+(\d+)/);
    const curSpan = curSpanMatch ? parseInt(curSpanMatch[1], 10) : 1;
    resizeDrag = {node: selected, cols, colW: Math.max(40, mainRect.width / cols), startRect, span: curSpan};
    document.documentElement.style.userSelect = "none";
    resizeGhost.hidden = false;
    resizeGhost.textContent = curSpan + " / " + cols + "열";
    place(resizeGhost, startRect);
  });

  window.addEventListener("pointermove", event => {
    if (!enabled) return;
    if (resizeDrag) {
      const width = Math.max(40, event.clientX - resizeDrag.startRect.left);
      const nextSpan = Math.max(1, Math.min(resizeDrag.cols, Math.round(width / resizeDrag.colW)));
      resizeDrag.span = nextSpan;
      resizeGhost.textContent = nextSpan + " / " + resizeDrag.cols + "열";
      Object.assign(resizeGhost.style, {
        left: resizeDrag.startRect.left + "px",
        top: resizeDrag.startRect.top + "px",
        width: Math.min(resizeDrag.colW * nextSpan, innerWidth - resizeDrag.startRect.left - 8) + "px",
        height: resizeDrag.startRect.height + "px",
      });
      return;
    }
    const sheet = narrow.matches && !panel.hidden && panel.getBoundingClientRect();
    const underSheet = sheet && (panel.classList.contains("sheet-top")
      ? event.clientY <= sheet.bottom : event.clientY >= sheet.top);
    hover = ownEvent(event) || underSheet ? null : pick(event.target);
    if (drag && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 8) {
      drag.moved = true;
      box.classList.add("dragging");
      document.documentElement.style.userSelect = "none";
    }
    if (drag?.moved) showDropLine(hover, event);
    paint();
  }, true);
  const isFilterSelect = target => target instanceof Element && Boolean(target.closest("select[data-filter-column]"));
  window.addEventListener("change", event => {
    if (!enabled || !draft || !isFilterSelect(event.target)) return;
    applyFilterView().catch(error => message(error.message));
  }, true);
  window.addEventListener("pointerdown", event => {
    if (!enabled || ownEvent(event) || event.button !== 0) return;
    if (draft && isFilterSelect(event.target)) return;
    if (filterActive) { suppress(event); return; }
    const node = pick(event.target);
    if (draft && node && node === selected && !event.shiftKey) drag = {node, x: event.clientX, y: event.clientY};
    suppress(event);
  }, true);
  let dragged = false;
  window.addEventListener("pointerup", event => {
    if (resizeDrag) {
      const done = resizeDrag;
      resizeDrag = null;
      resizeGhost.hidden = true;
      document.documentElement.style.userSelect = "";
      change("set_style", {property: "grid-column", value: "span " + done.span}, done.node.dataset.partId).catch(error => message(error.message));
      suppress(event);
      return;
    }
    if (!enabled || ownEvent(event) || event.button !== 0) { clearDrag(); return; }
    if (draft && isFilterSelect(event.target)) return;
    const other = pick(event.target);
    if (drag?.moved && other && other !== drag.node && drag.node.parentElement === other.parentElement) {
      dragged = true;
      const rect = other.getBoundingClientRect();
      const horizontal = Math.abs(event.clientX - drag.x) > Math.abs(event.clientY - drag.y);
      const before = horizontal ? event.clientX < rect.x + rect.width / 2 : event.clientY < rect.y + rect.height / 2;
      const where = before ? "before" : "after";
      change("move", {other: other.dataset.partId, where}, drag.node.dataset.partId).catch(error => message(error.message));
      setTimeout(() => { dragged = false; }, 400);
    }
    clearDrag();
    suppress(event);
  }, true);
  window.addEventListener("pointercancel", () => {
    clearDrag();
    if (resizeDrag) {
      resizeDrag = null;
      resizeGhost.hidden = true;
      document.documentElement.style.userSelect = "";
    }
  }, true);
  window.addEventListener("click", event => {
    if (!enabled || ownEvent(event)) return;
    if (draft && isFilterSelect(event.target)) return;
    suppress(event);
    if (dragged) return;
    const node = pick(event.target);
    if (draft && event.shiftKey && node) {
      if (multiSelect.has(node)) multiSelect.delete(node);
      else multiSelect.add(node);
      paint();
      return;
    }
    if (multiSelect.size) clearMultiSelect();
    select(node).catch(error => message(error.message));
  }, true);
  window.addEventListener("dblclick", event => {
    if (!enabled || !draft || ownEvent(event)) return;
    const fieldEl = event.target instanceof Element ? event.target.closest("[data-field]") : null;
    const partEl = fieldEl?.closest("[data-part-id]");
    if (!fieldEl || !partEl || fieldEl.closest("[data-part-id]") !== partEl) return;
    suppress(event);
    closeInlineEdit();
    const fieldName = fieldEl.dataset.field;
    const rect = fieldEl.getBoundingClientRect();
    const inp = el("input", undefined, "inline-edit");
    inp.type = "text";
    inp.autocomplete = "off";
    inp.value = fieldEl.textContent.trim();
    inp.setAttribute("aria-label", (fieldNames[fieldName] || fieldName) + " 바로 편집");
    Object.assign(inp.style, {
      left: Math.max(8, rect.left) + "px",
      top: Math.max(52, rect.top) + "px",
      width: Math.max(140, Math.min(rect.width + 24, innerWidth - rect.left - 16)) + "px",
      height: Math.max(30, rect.height + 6) + "px",
    });
      const commit = async () => {
        const nextVal = inp.value;
        const oldVal = fieldEl.textContent.trim();
        const pid = partEl.dataset.partId;
        closeInlineEdit();
        if (nextVal !== oldVal) {
          if ((fieldName === "value" || fieldName === "unit") && config.inventory?.[pid]?.shape === "single") {
            const pInfo = (selected === partEl && details) ? details : await api("part", {id: pid});
            await commitSingleField(pid, fieldName, nextVal, pInfo.values);
          } else {
            await change("set_field", {field: fieldName, value: nextVal}, pid);
          }
        }
      };
      inp.addEventListener("keydown", e => {
        if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); commit().catch(err => message(err.message)); }
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeInlineEdit(); }
      });
    inp.addEventListener("blur", () => { if (inlineEditor === inp) closeInlineEdit(); });
    inlineEditor = inp;
    editor.append(inp);
    inp.focus();
    inp.select();
  }, true);
  window.addEventListener("keydown", event => {
    if (enabled && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      suppress(event);
      studio.openPalette();
      return;
    }
    if (inlineEditor && event.key === "Escape") { suppress(event); closeInlineEdit(); return; }
    if (studio.isOpen()) {
      if (event.key === "Escape") { suppress(event); studio.closeAll(); }
      return;
    }
    if (ideas.dialog.open) return;
    if (sourceTable.isOpen()) {
      const inInput = sourceTable.hasActiveEdit() || event.composedPath().some(node => node instanceof Element &&
        node.matches("input,textarea,select,[contenteditable]"));
      if (inInput) return;
      if (event.key === "Escape") {
        suppress(event);
        sourceTable.close();
        return;
      }
      if (draft && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        suppress(event);
        timeline(event.shiftKey ? "redo" : "undo").catch(error => message(error.message));
        return;
      }
      if (draft && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
        suppress(event);
        timeline("redo").catch(error => message(error.message));
        return;
      }
      return;
    }
    if (!enabled || event.composedPath().some(node => node instanceof Element &&
      node.matches("input,textarea,select,[contenteditable]"))) return;
    const run = promise => promise.catch(error => message(error.message));
    if (event.key === "Escape") {
      suppress(event);
      if (multiSelect.size) { clearMultiSelect(); paint(); return; }
      run(select(null));
      return;
    }
    if (draft && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
      suppress(event); run(timeline(event.shiftKey ? "redo" : "undo")); return;
    }
    if (draft && (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
      suppress(event); run(timeline("redo")); return;
    }
    if (!event.key.startsWith("Arrow") || ownEvent(event)) return;
    const nodes = [...document.querySelectorAll(candidate)].filter(node => node.getClientRects().length);
    if (!nodes.length) return;
    suppress(event);
    const step = ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1;
    const at = nodes.indexOf(selected);
    const node = nodes[at < 0 ? (step < 0 ? nodes.length - 1 : 0) : Math.max(0, Math.min(nodes.length - 1, at + step))];
    node.scrollIntoView({block: "nearest"});
    run(select(node));
  }, true);
  window.addEventListener("scroll", paint, true);
  window.addEventListener("resize", () => {
    paint();
    revealSelection();
    paint();
  });

  async function poll() {
    try {
      const state = await api("state");
      if (draft && state.version !== version && !mutating) {
        const notice = external !== state.external
          ? {text: "파일이 편집기 밖에서 바뀌었어요. 새 내용을 불러왔어요."} : null;
        external = state.external;
        const synced = await api("sync");
        await applyLiveSync(synced, selected?.dataset.partId, notice);
        return;
      }
      if (draft) {
        external = state.external;
        const nextHistory = {
          undo: Boolean(state.undo),
          redo: Boolean(state.redo),
          index: state.index ?? 0,
          history: state.history || [],
        };
        if (JSON.stringify(nextHistory) !== JSON.stringify(historyState)) {
          historyState = nextHistory;
          syncUndoRedo();
          studio.syncToolbar(historyState);
          if (panel.querySelector(".history")) drawHistory(panel);
        }
      }
      const open = state.notes.filter(note => note.status === "open");
      const upcoming = state.previews || [];
      if (JSON.stringify(open) !== JSON.stringify(notes) || JSON.stringify(upcoming) !== JSON.stringify(savedPreviews)) {
        notes = open;
        savedPreviews = upcoming;
        drawNotes();
        paint();
      }
    } catch {}
  }

  const studio = createStudio({
    config, host, editor, el, button, api, select, partById, nameOf, slotOf, message,
    applyTheme: args => change("theme", args),
    applyAutofix,
    insertPart: (anchor, args) => change("add", args, anchor),
    resolveMismatch,
    resolveStale,
    toggleTable: trigger => sourceTable.toggle(trigger),
    timeline,
    getHistory: () => historyState,
    getNodes: () => [...document.querySelectorAll(candidate)].filter(node => node.getClientRects().length),
    getSelectedId: () => selected?.dataset.partId || null,
    openIdeas: () => { collapsed = true; ideas.show(); paint(); },
    openFirstMix: () => ideas.openFirst(),
    initialScheme: scheme,
    onSchemeChange: next => { scheme = next; persist(); },
  });
  const sourceTable = createSourceTable({
    config, editor, el, button, api,
    onRebind: (edits, selectedId) => change("rebind", {edits, selected: selectedId}, undefined, undefined, {queue: true}),
    onOpenChange: () => { paint(); positionToast(); },
    onTraceBadge: text => studio.setTableBadge(text),
    getSelectedId: () => selected?.dataset.partId || null,
    message,
    isFilterActive: () => filterActive,
  });
  const ideas = createIdeas({config, editor, el, button, api, partById, safeText, paint, select, studio,
    onShowEvidence: async (ev, triggerEl) => {
      if (ideas.dialog.open) ideas.dialog.close();
      await sourceTable.open(triggerEl);
      sourceTable.highlight({table: ev.table, rows: ev.rows, formula: ev.formula || ""});
    },
    apply: (plan, swaps, noticeExtra) => change("layout", swaps?.length ? {plan, swaps} : {plan}, undefined, noticeExtra),
    async memo(node, request) {
      await select(node);
      const field = panel.querySelector("textarea");
      field.value = request;
      field.focus();
    }
  });
  setEnabled(enabled);
  if (saved.y !== undefined) {
    ideas.hide();
    requestAnimationFrame(() => scrollTo(saved.x || 0, saved.y));
  }
  if (saved.id) select(partById(saved.id)).catch(error => message(error.message));
  if (saved.notice) {
    const notice = saved.notice;
    message(notice.text || notice, notice.undo);
  }
  poll();
  setInterval(poll, 950);
})();
