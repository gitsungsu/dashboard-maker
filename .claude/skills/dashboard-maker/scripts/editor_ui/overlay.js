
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
  document.head.append(el("style",
    html + "[data-docked]){padding-right:calc(min(358px,34vw) + 24px)!important}" +
    html + "[data-sheet]){padding-bottom:calc(min(56vh,500px) + 64px)!important}"));
  const key = "dashboard-maker:" + location.pathname;
  let saved = {};
  try { saved = JSON.parse(sessionStorage.getItem(key) || "{}"); } catch {}
  const store = (data) => { try { sessionStorage.setItem(key, JSON.stringify(data)); } catch {} };
  const version = draft ? config.version : null;
  let external = saved.external;
  let enabled = saved.enabled ?? true;
  let collapsed = true, side = "right";
  let selected = null, hover = null, details = null, original = null, drag = null;
  let notes = [], savedPreviews = [], previews = new Map(), toastTimer, selectionRequest = 0, mutating = false;
  const toggle = button("", () => setEnabled(!enabled), "toggle");
  const showPanel = button("메모 보기", () => {
    collapsed = false;
    drawPanel();
    paint();
    revealSelection();
  }, "show-panel");
  const panel = el("aside", undefined, "panel");
  panel.setAttribute("aria-label", "부품 편집");
  const box = el("div", undefined, "box");
  const tag = el("div", undefined, "tag");
  const toast = el("div", undefined, "toast");
  toast.setAttribute("role", "status");
  const pins = el("div");
  editor.append(toggle, showPanel, panel, box, tag, pins, toast);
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
    if (result.status === 409) reload(selected?.dataset.partId, payload.error);
    if (!result.ok) throw new Error(payload.error);
    return payload;
  }

  function persist(extra = {}) {
    store({enabled, external, ...extra});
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

  function setEnabled(value) {
    enabled = value;
    toggle.textContent = value ? "에디터 끄기" : "에디터 켜기";
    toggle.setAttribute("aria-pressed", String(value));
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
      if (!parent || parent.closest("input,textarea,select,script,style,[hidden],[aria-hidden=true],[contenteditable],dashboard-maker-preview")) continue;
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

  function paint() {
    panel.hidden = !enabled || collapsed;
    host.toggleAttribute("data-docked", enabled && draft && !narrow.matches);
    host.toggleAttribute("data-sheet", !panel.hidden && narrow.matches);
    panel.classList.toggle("left", side === "left");
    editor.classList.toggle("panel-left", !panel.hidden && side === "left" && !narrow.matches);
    showPanel.hidden = !enabled || !collapsed;
    showPanel.textContent = !draft && (savedPreviews.length || notes.some(note => note.preview))
      ? "메모·미리보기 보기" : "메모 보기";
    const node = enabled && (hover || selected);
    box.hidden = tag.hidden = !node;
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
      const top = topSheet ? panelRect.bottom + 4 : 4;
      const bottom = panelRect && narrow.matches && !topSheet ? panelRect.top : innerHeight;
      tag.style.maxWidth = (right - left) + "px";
      tag.style.left = Math.max(left, Math.min(rect.x, right - tag.offsetWidth)) + "px";
      tag.style.top = Math.max(top, Math.min(rect.y - tag.offsetHeight - 4,
        bottom - tag.offsetHeight - 4)) + "px";
    }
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

  async function change(action, args, id = selected?.dataset.partId) {
    if (mutating) return;
    mutating = true;
    try {
      const result = await api(action, {id, args});
      if (result.version === version) {
        message("이미 같은 내용이에요.");
        return;
      }
      const notice = "‘" + result.name + "’ 부품을 편집했어요. 나머지 " + result.count + "개 부품은 그대로예요.";
      reload(result.selected, {text: notice, undo: true});
    } finally { mutating = false; }
  }

  async function timeline(action) {
    if (!draft || mutating) return;
    mutating = true;
    try {
      await api(action);
      reload(selected?.dataset.partId, {text: action === "undo" ? "마지막 작업을 되돌렸어요." : "작업을 다시 적용했어요."});
    } finally { mutating = false; }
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
      input(block, label, type, value, value => apply(prop, value ? prefix + value + suffix : ""), attrs);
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
    query.placeholder = "예: 동그란 그래프";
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

  function draftPanel(node) {
    const info = details;
    panel.append(el("p", info.kind + " · " + slotOf(node)));
    const word = info.word;
    panel.append(el("p", "이 부품의 이름: " + word.name +
      (word.aliases.length ? " · 같은 말: " + word.aliases.join(", ") : "")));
    if (word.caution) panel.append(el("p", word.caution));
    if (word.confusable.length) panel.append(el("p", "헷갈리기 쉬운 말: " +
      word.confusable.map(item => item.name).join(", ")));
    const outer = node.parentElement?.closest(candidate);
    if (outer) panel.append(button("바깥 부품 고르기", () => select(outer)));
    variants(section("모양 바꾸기"), info.variants,
      (variant, kind, override) => change("swap", {variant, kind, override}), info.variant);
    if (info.cross.length) crossPicker(section("다른 부품으로 바꾸기"), info, node);
    const words = section("글자");
    for (const [field, value] of Object.entries(info.fields)) {
      input(words, fieldNames[field] || "추가 글자", "text", value,
        value => change("set_field", {field, value}));
    }
    sizeControls(section("크기·색"), node.style, (property, value) => change("set_style", {property, value}), sizes);
    const move = section("옮기기");
    const index = info.siblings.indexOf(node.dataset.partId);
    const prev = button("앞으로", () => change("move", {other: info.siblings[index - 1], where: "before"}));
    const next = button("뒤로", () => change("move", {other: info.siblings[index + 1], where: "after"}));
    prev.disabled = index < 1;
    next.disabled = index >= info.siblings.length - 1;
    toolRow(move, [prev, next]);
    move.append(el("p", "화면에서 고른 부품을 같은 묶음의 다른 부품 쪽으로 끌어서 옮길 수 있어요."));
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

  function drawPanel() {
    const heading = el("div", undefined, "panel-heading");
    heading.append(button("접기", () => select(null), "close"));
    if (!draft) {
      const label = () => side === "right" ? "패널을 왼쪽으로" : "패널을 오른쪽으로";
      const relocate = button(label(), () => {
        side = side === "right" ? "left" : "right";
        relocate.textContent = label();
        paint();
      }, "close relocate");
      heading.append(relocate);
    }
    const node = selected;
    heading.append(el("h2", node ? (draft ? nameOf(node) : original.name) : "부품 편집"));
    panel.replaceChildren(heading);
    if (!node) {
      panel.append(el("p", "화면에서 바꿀 부품을 골라 주세요."));
      drawNotes();
      return;
    }
    if (draft) {
      if (!details) return;
      draftPanel(node);
      toolRow(panel, [button("실행 취소", () => timeline("undo")), button("다시 실행", () => timeline("redo"))]);
    } else {
      foreignPanel(node);
    }
    const memo = section("메모");
    const text = labeled(memo, "요청 내용", el("textarea"));
    memo.append(button("이 부품에 메모 남기기", async () => {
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
    }));
    drawNotes();
  }

  const ownEvent = event => event.composedPath().includes(host);
  function suppress(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  window.addEventListener("pointermove", event => {
    if (!enabled) return;
    const sheet = narrow.matches && !panel.hidden && panel.getBoundingClientRect();
    const underSheet = sheet && (panel.classList.contains("sheet-top")
      ? event.clientY <= sheet.bottom : event.clientY >= sheet.top);
    hover = ownEvent(event) || underSheet ? null : pick(event.target);
    if (drag && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 8) drag.moved = true;
    paint();
  }, true);
  window.addEventListener("pointerdown", event => {
    if (!enabled || ownEvent(event) || event.button !== 0) return;
    const node = pick(event.target);
    if (draft && node && node === selected) drag = {node, x: event.clientX, y: event.clientY};
    suppress(event);
  }, true);
  let dragged = false;
  window.addEventListener("pointerup", event => {
    if (!enabled || ownEvent(event) || event.button !== 0) { drag = null; return; }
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
    drag = null;
    suppress(event);
  }, true);
  window.addEventListener("click", event => {
    if (!enabled || ownEvent(event)) return;
    suppress(event);
    if (!dragged) select(pick(event.target)).catch(error => message(error.message));
  }, true);
  window.addEventListener("keydown", event => {
    if (!enabled || event.composedPath().some(node => node instanceof Element &&
      node.matches("input,textarea,select,[contenteditable]"))) return;
    const run = promise => promise.catch(error => message(error.message));
    if (event.key === "Escape") { suppress(event); run(select(null)); return; }
    if (draft && event.ctrlKey && event.key.toLowerCase() === "z") {
      suppress(event); run(timeline(event.shiftKey ? "redo" : "undo")); return;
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
        reload(selected?.dataset.partId, notice);
        return;
      }
      if (draft) external = state.external;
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

  setEnabled(enabled);
  if (saved.y !== undefined) requestAnimationFrame(() => scrollTo(saved.x || 0, saved.y));
  if (saved.id) select(partById(saved.id)).catch(error => message(error.message));
  if (saved.notice) {
    const notice = saved.notice;
    message(notice.text || notice, notice.undo);
  }
  poll();
  setInterval(poll, 950);
})();
