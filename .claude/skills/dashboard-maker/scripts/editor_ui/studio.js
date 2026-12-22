// Studio Pro workbench engine: top toolbar, dual-engine audit + autofix,
// visual component library, spec/clean-HTML export, viewport/scheme/grid previews.
function createStudio({
  config, host, editor, el, button, api, select, partById, nameOf, slotOf,
  message, applyTheme, applyAutofix, insertPart, resolveMismatch, resolveStale, toggleTable, timeline, getHistory, getNodes,
  getSelectedId, openIdeas, openFirstMix, initialScheme = "auto", onSchemeChange, onViewportChange
}) {
  const draft = config.mode === "draft";
  const SCHEME_MODES = ["auto", "dark", "light"];
  const SCHEME_LABELS = {auto: "자동", light: "밝게", dark: "어둡게"};
  const VIEW_MODES = [["full", "데스크톱", "desktop"], ["768", "태블릿 768", "tablet"], ["390", "모바일 390", "mobile"]];
  const RULE_TEXT = {
    overflow: ["화면이 가로로 넘쳐요", "폭을 줄이거나 줄을 나눠 주세요."],
    clip: ["글자가 잘려요", "공간을 넓히거나 여러 줄로 보여 주세요."],
    overlap: ["글자가 서로 겹쳐요", "글자 사이의 공간을 넓혀 주세요."],
    contrast: ["글자와 바탕의 밝기 차이가 작아요", "글자와 바탕의 밝기 차이를 키워 주세요."],
    touch: ["누르는 곳이 24픽셀보다 작아요", "손이 닿는 영역을 키워 주세요."],
    "keep-all": ["한글 단어가 중간에서 끊길 수 있어요", "단어 단위 줄바꿈을 켜 주세요."],
    uppercase: ["대문자 사이가 넓은 글자가 있어요", "보통 문장처럼 적어 주세요."],
    unit: ["값의 단위가 없어요", "숫자 옆이나 기준 줄에 단위를 적어 주세요."],
    asof: ["기준 시각이 없어요", "언제 잰 값인지 적어 주세요."],
    fake: ["가짜 데이터 표시가 없어요", "값의 기준 줄에 ‘가짜 데이터’를 적어 주세요."],
    source: ["공개 자료 출처가 없어요", "기준 줄에 공개 자료와 출처 이름을 표시해 주세요."],
  };

  const DATA_RULES = new Set(["mismatch", "stale", "shared", "mixed-sample", "unit", "asof", "source", "fake", "contract"]);
  let scheme = SCHEME_MODES.includes(initialScheme) ? initialScheme : "auto";
  let viewport = "full";
  let showGrid = false;
  let editorEnabled = true;
  let schemeStyle = null;
  let viewportStyle = null;
  let healthCache = {fix: 0, warn: 0, findings: [], screenFix: 0, screenWarn: 0, dataWarn: 0};

  const gridOverlay = el("div", undefined, "grid-overlay");
  gridOverlay.hidden = true;
  gridOverlay.setAttribute("aria-hidden", "true");
  editor.append(gridOverlay);

  // --- Color & WCAG 2.1 Contrast ---
  function parseColor(raw) {
    if (!raw) return null;
    const text = String(raw).trim().toLowerCase();
    const hex = text.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/);
    if (hex) {
      const value = hex[1].length === 3 ? hex[1].split("").map(c => c + c).join("") : hex[1];
      return [parseInt(value.slice(0, 2), 16), parseInt(value.slice(2, 4), 16), parseInt(value.slice(4, 6), 16), 1];
    }
    const rgb = text.match(/^rgba?\(([^)]+)\)$/);
    if (rgb) {
      const nums = rgb[1].split(/[\s,/]+/).filter(Boolean).map(Number);
      if (nums.length >= 3 && nums.slice(0, 3).every(Number.isFinite)) {
        return [nums[0], nums[1], nums[2], nums.length >= 4 && Number.isFinite(nums[3]) ? nums[3] : 1];
      }
    }
    return null;
  }

  function effectiveBg(node) {
    for (let item = node; item && item.nodeType === 1; item = item.parentElement) {
      const parsed = parseColor(getComputedStyle(item).backgroundColor);
      if (parsed && parsed[3] > 0.05) return parsed;
    }
    const isDark = scheme === "dark" || (scheme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    return isDark ? [23, 28, 33, 1] : [255, 255, 255, 1];
  }

  function luminance(rgb) {
    const channels = rgb.slice(0, 3).map(v => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
  }

  function contrastReport(fg, bgOrNode) {
    const fgRgb = parseColor(fg);
    const bgRgb = typeof bgOrNode === "string" ? parseColor(bgOrNode) : effectiveBg(bgOrNode);
    if (!fgRgb || !bgRgb) return null;
    const [lo, hi] = [luminance(fgRgb), luminance(bgRgb)].sort((a, b) => a - b);
    const ratio = (hi + 0.05) / (lo + 0.05);
    const level = ratio >= 7 ? "AAA" : ratio >= 4.5 ? "AA" : "부족";
    return {ratio, formatted: ratio.toFixed(1) + ":1", level, ok: ratio >= 4.5};
  }

  // --- Non-destructive Scheme / Viewport / Grid Overlays ---
  function applySchemeStyle() {
    if (!editorEnabled || scheme === "auto") {
      schemeStyle?.remove();
      schemeStyle = null;
    } else {
      if (!schemeStyle || !schemeStyle.isConnected) {
        schemeStyle = document.getElementById("dm-preview-scheme") || document.createElement("style");
        schemeStyle.id = "dm-preview-scheme";
        document.head.append(schemeStyle);
      }
      schemeStyle.textContent = ":root { color-scheme: " + scheme + " !important; }";
    }
    editor.style.colorScheme = scheme === "auto" ? "light dark" : scheme;
    for (const btn of editor.querySelectorAll(".scheme-cycle")) {
      btn.textContent = "색상: " + SCHEME_LABELS[scheme];
      btn.setAttribute("aria-label", "색상 미리보기 전환 (현재 " + SCHEME_LABELS[scheme] + ")");
    }
    for (const btn of editor.querySelectorAll(".wb-scheme button")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.mode === scheme));
    }
  }

  function applyViewportStyle() {
    if (!editorEnabled || !draft || viewport === "full") {
      viewportStyle?.remove();
      viewportStyle = null;
    } else {
      if (!viewportStyle || !viewportStyle.isConnected) {
        viewportStyle = document.getElementById("dm-preview-viewport") || document.createElement("style");
        viewportStyle.id = "dm-preview-viewport";
        document.head.append(viewportStyle);
      }
      const extra = viewport === "390"
        ? "grid-template-columns: minmax(0,1fr) !important; grid-auto-rows: auto !important; padding: 12px !important; gap: 12px !important; } main > [data-part-id] { grid-column: auto !important; grid-row: auto !important; padding: 16px !important; }"
        : "}";
      viewportStyle.textContent = "main { max-width: " + viewport + "px !important; margin-inline: auto !important; " + extra;
    }
    for (const btn of editor.querySelectorAll(".wb-view button")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.view === viewport));
    }
    requestAnimationFrame(paintGrid);
  }

  function paintGrid() {
    if (!editorEnabled || !draft || !showGrid) {
      gridOverlay.hidden = true;
      return;
    }
    const main = document.querySelector("main");
    if (!main) {
      gridOverlay.hidden = true;
      return;
    }
    const rect = main.getBoundingClientRect();
    const cs = getComputedStyle(main);
    const padL = parseFloat(cs.paddingLeft) || 0;
    const padR = parseFloat(cs.paddingRight) || 0;
    const gap = parseFloat(cs.columnGap) || 0;
    const tracks = cs.gridTemplateColumns.split(" ").filter(Boolean);
    const cols = tracks.length || 1;
    gridOverlay.hidden = false;
    Object.assign(gridOverlay.style, {
      left: (rect.left + padL) + "px",
      top: Math.max(48, rect.top) + "px",
      width: Math.max(0, rect.width - padL - padR) + "px",
      height: Math.max(0, Math.min(rect.bottom, innerHeight) - Math.max(48, rect.top)) + "px",
      gridTemplateColumns: tracks.join(" "),
      columnGap: gap + "px",
    });
    if (gridOverlay.children.length !== cols) {
      gridOverlay.replaceChildren(...Array.from({length: cols}, (_, i) => el("span", String(i + 1), "grid-col")));
    }
  }

  function setScheme(next) {
    scheme = SCHEME_MODES.includes(next) ? next : "auto";
    applySchemeStyle();
    onSchemeChange?.(scheme);
  }

  function cycleScheme() {
    setScheme(SCHEME_MODES[(SCHEME_MODES.indexOf(scheme) + 1) % SCHEME_MODES.length]);
  }

  function setViewport(next) {
    viewport = ["full", "768", "390"].includes(next) ? next : "full";
    applyViewportStyle();
    updateHealthPill();
    onViewportChange?.(viewport);
  }

  function viewportLabel() {
    return viewport === "full" ? "데스크톱" : viewport + "px";
  }

  function toggleGrid() {
    showGrid = !showGrid;
    for (const btn of editor.querySelectorAll(".wb-grid-btn")) {
      btn.setAttribute("aria-pressed", String(showGrid));
    }
    paintGrid();
  }

  // --- Workbench Top Bar (Desktop Draft Mode) ---
  const workbench = el("div", undefined, "workbench-bar");
  workbench.setAttribute("role", "toolbar");
  workbench.setAttribute("aria-label", "스튜디오 작업 막대");
  const wbLeft = el("div", undefined, "wb-group wb-left");
  const wbCenter = el("div", undefined, "wb-group wb-center");
  const wbRight = el("div", undefined, "wb-group wb-right");
  const healthGroup = el("div", undefined, "health-group");
  const healthPill = button("화면 검사 중…", () => openAudit(), "health-pill");
  const dataPill = button("데이터 확인 중…", () => openAudit("data"), "health-pill data-pill");
  healthGroup.append(healthPill, dataPill);
  const wbTitle = el("strong", document.title || "대시보드 시안", "wb-title");
  wbLeft.append(createIcon("studio", 16), wbTitle, healthGroup);

  const viewSeg = el("div", undefined, "seg wb-view");
  for (const [val, label, icon] of VIEW_MODES) {
    const btn = button("", () => setViewport(val));
    btn.dataset.view = val;
    btn.title = label;
    btn.setAttribute("aria-label", label);
    btn.setAttribute("aria-pressed", String(val === viewport));
    btn.append(createIcon(icon, 14));
    viewSeg.append(btn);
  }
  const schemeSeg = el("div", undefined, "seg wb-scheme");
  for (const [val, label, icon] of [["auto", "자동", "auto"], ["light", "밝게", "sun"], ["dark", "어둡게", "moon"]]) {
    const btn = button("", () => setScheme(val));
    btn.dataset.mode = val;
    btn.title = "색상: " + label;
    btn.setAttribute("aria-label", "색상 미리보기: " + label);
    btn.setAttribute("aria-pressed", String(val === scheme));
    btn.append(createIcon(icon, 14));
    schemeSeg.append(btn);
  }
  const gridBtn = button("", () => toggleGrid(), "wb-icon-btn wb-grid-btn");
  gridBtn.title = "격자 가이드";
  gridBtn.setAttribute("aria-label", "격자 가이드 토글");
  gridBtn.setAttribute("aria-pressed", "false");
  gridBtn.append(createIcon("grid", 14));
  wbCenter.append(viewSeg, schemeSeg, gridBtn);

  const wbUndo = button("", () => timeline?.("undo"), "wb-icon-btn wb-undo");
  wbUndo.title = "실행 취소 (Ctrl+Z)";
  wbUndo.setAttribute("aria-label", "작업 막대 실행 취소");
  wbUndo.append(createIcon("undo", 14));
  const wbStep = el("span", "1/1", "wb-step");
  const wbRedo = button("", () => timeline?.("redo"), "wb-icon-btn wb-redo");
  wbRedo.title = "다시 실행 (Ctrl+Y)";
  wbRedo.setAttribute("aria-label", "작업 막대 다시 실행");
  wbRedo.append(createIcon("redo", 14));
  const wbAdd = button("부품", () => openLibrary(), "wb-btn");
  wbAdd.prepend(createIcon("plus", 13));
  const wbTable = button("원본 표", () => toggleTable?.(wbTable), "wb-btn wb-table-btn");
  wbTable.hidden = !config.hasTable;
  const wbMix = button("시안 믹스", () => openFirstMix?.(), "wb-btn wb-primary");
  wbMix.prepend(createIcon("mix", 13));
  const wbSpec = button("설계서", () => openSpec(), "wb-btn");
  wbSpec.prepend(createIcon("spec", 13));
  const wbFind = button("찾기", () => openPalette(), "wb-btn");
  wbFind.title = "빠른 찾기 (Ctrl+K)";
  wbFind.prepend(createIcon("search", 13));
  wbRight.append(wbUndo, wbStep, wbRedo, wbTable, wbAdd, wbSpec, wbFind, wbMix);
  workbench.append(wbLeft, wbCenter, wbRight);
  if (draft) editor.append(workbench);
  else workbench.hidden = true;

  function syncToolbar(historyState) {
    if (!draft) return;
    wbTitle.textContent = document.title || "대시보드 시안";
    const total = Math.max(1, historyState?.history?.length || 1);
    const cur = Math.min((historyState?.index ?? 0) + 1, total);
    wbStep.textContent = cur + "/" + total;
    wbUndo.disabled = !historyState?.undo;
    wbRedo.disabled = !historyState?.redo;
    wbSpec.hidden = !config.theme;
    wbTable.hidden = !config.hasTable;
  }

  let tableBadgeText = "원본 표";
  function setTableBadge(text) {
    tableBadgeText = text || "원본 표";
    wbTable.textContent = tableBadgeText;
    for (const btn of editor.querySelectorAll(".quick-table-btn")) {
      btn.hidden = !config.hasTable;
      btn.textContent = tableBadgeText;
    }
  }

  function syncEnabled(value) {
    editorEnabled = Boolean(value);
    if (draft) workbench.hidden = !editorEnabled;
    applySchemeStyle();
    applyViewportStyle();
    paintGrid();
  }

  // --- Shared Modal Helper ---
  function makeModal(label, cls) {
    const dialog = el("dialog", undefined, "modal " + cls);
    dialog.setAttribute("aria-label", label);
    editor.append(dialog);
    return dialog;
  }

  const auditModal = makeModal("실시간 품질 검사", "audit-modal");
  const specModal = makeModal("설계서 미리보기", "spec-modal");
  const libraryModal = makeModal("부품 창고", "library-modal");
  const paletteModal = makeModal("빠른 찾기", "palette-modal");

  function closeAll() {
    for (const d of [auditModal, specModal, libraryModal, paletteModal]) {
      if (d.open) d.close();
    }
  }

  function isOpen() {
    return Boolean(auditModal.open || specModal.open || libraryModal.open || paletteModal.open);
  }

  // --- Dual-Engine Quality Audit (Static + Live Rendered) ---
  function runRenderedChecks() {
    if (typeof __dmRenderChecks !== "function") return [];
    const prevVis = host.style.visibility;
    host.style.setProperty("visibility", "hidden", "important");
    let raw = [];
    try {
      const [found] = __dmRenderChecks();
      raw = found || [];
    } catch {
      raw = [];
    } finally {
      if (prevVis) host.style.visibility = prevVis;
      else host.style.removeProperty("visibility");
    }
    return raw.map(([rule, partId]) => {
      const node = partId ? partById(partId) : null;
      const [problem, fix] = RULE_TEXT[rule] || [rule, "화면을 확인해 주세요."];
      const name = node ? nameOf(node) : "시안 전체";
      const slot = node ? (node.dataset.slot || "화면 전체") : "화면 전체";
      return {
        rule,
        engine: "rendered",
        level: node?.dataset.userChoice === "true" ? "확인해 보세요" : "고쳐야 함",
        part: name,
        slot,
        part_id: partId || null,
        message: name + " (" + slot + ") · " + problem + ". " + fix,
      };
    });
  }

  async function collectDualAudit() {
    const staticRes = await api("audit");
    const staticItems = (staticRes.findings || []).map(item => ({...item, engine: "static"}));
    const renderedItems = runRenderedChecks();
    const seen = new Set(staticItems.map(i => i.rule + "|" + (i.part_id || "")));
    const merged = [...staticItems];
    for (const item of renderedItems) {
      const key = item.rule + "|" + (item.part_id || "");
      if (!seen.has(key)) {
        seen.add(key);
        merged.push(item);
      }
    }
    const screenItems = merged.filter(f => !DATA_RULES.has(f.rule));
    const dataItems = merged.filter(f => DATA_RULES.has(f.rule));
    const fix = merged.filter(f => f.level === "고쳐야 함").length;
    const warn = merged.length - fix;
    const screenFix = screenItems.filter(f => f.level === "고쳐야 함").length;
    const screenWarn = screenItems.length - screenFix;
    const dataWarn = dataItems.length;
    healthCache = {fix, warn, findings: merged, screenFix, screenWarn, dataWarn};
    updateHealthPill();
    return healthCache;
  }

  function dataIssuesSummary() {
    const inv = Object.values(config.inventory || {});
    const measured = inv.filter(p => p.type && p.type !== "unknown").length;
    const timeIssues = inv.filter(p => p.time_issue).length;
    const mismatches = inv.filter(p => p.mismatch).length;
    return {total: inv.length, measured, timeIssues, mismatches};
  }

  function updateHealthPill() {
    if (!draft) return;
    const {screenFix, screenWarn, dataWarn} = healthCache;
    const scope = viewportLabel();
    healthPill.classList.remove("ok", "fix", "warn");
    healthPill.title = "정적·화면 검사 범위: " + scope + " · 색상 " + SCHEME_LABELS[scheme];
    if (!screenFix && !screenWarn) {
      healthPill.classList.add("ok");
      healthPill.textContent = "화면 검사 통과 · " + scope;
    } else if (screenFix > 0) {
      healthPill.classList.add("fix");
      healthPill.textContent = "화면 수정 " + screenFix + (screenWarn ? " · 확인 " + screenWarn : "");
    } else {
      healthPill.classList.add("warn");
      healthPill.textContent = "화면 확인 " + screenWarn;
    }
    const ds = dataIssuesSummary();
    const totalDataIssues = dataWarn + ds.timeIssues;
    dataPill.classList.remove("ok", "fix", "warn");
    dataPill.title = "저장값·단위·출처·시간축 검사 (전체 " + ds.total + "개 중 " + ds.measured + "개 확인)";
    if (totalDataIssues === 0) {
      dataPill.classList.add("ok");
      dataPill.textContent = "데이터 확인 · " + ds.measured + "/" + ds.total;
    } else if (ds.mismatches > 0 || healthCache.findings.some(f => ["mismatch", "stale", "shared", "contract"].includes(f.rule))) {
      dataPill.classList.add("fix");
      dataPill.textContent = "데이터 불일치 " + totalDataIssues;
    } else {
      dataPill.classList.add("warn");
      dataPill.textContent = "데이터 확인 " + totalDataIssues;
    }
  }

  async function refreshHealth() {
    if (!draft) return;
    try {
      await collectDualAudit();
    } catch {}
  }

  async function openAudit(initialFilter = "all") {
    if (!draft) return;
    closeAll();
    let filter = initialFilter;
    const head = el("div", undefined, "modal-head");
    const title = el("strong", "실시간 품질 검사");
    const actions = el("div", undefined, "modal-actions");
    const fixBtn = button("자동 보정", async () => {
      fixBtn.disabled = true;
      try {
        const res = await applyAutofix?.();
        if (res?.fixed === 0) message("자동으로 보정할 항목이 없어요.");
        await loadAudit();
      } finally {
        fixBtn.disabled = false;
      }
    }, "wb-btn wb-primary");
    fixBtn.prepend(createIcon("fix", 13));
    const rerun = button("다시 검사", () => loadAudit());
    const close = button("닫기", () => auditModal.close());
    actions.append(fixBtn, rerun, close);
    head.append(title, actions);
    const body = el("div", undefined, "modal-body");
    auditModal.replaceChildren(head, body);
    auditModal.showModal();
    await loadAudit();

    async function loadAudit() {
      body.replaceChildren(el("p", "정적·화면 품질을 함께 검사하고 있어요…"));
      try {
        const result = await collectDualAudit();
        const drawList = () => {
          body.replaceChildren();
          const ds = dataIssuesSummary();
          const scopeText = "화면 검사 (" + viewportLabel() + " · " + SCHEME_LABELS[scheme] + "): " +
            (result.screenFix ? "수정 " + result.screenFix : "수정 0") +
            (result.screenWarn ? " · 확인 " + result.screenWarn : "") +
            "  |  데이터 확인 (" + ds.measured + "/" + ds.total + "개): " +
            (result.dataWarn + ds.timeIssues ? "주의 " + (result.dataWarn + ds.timeIssues) : "문제 없음");
          const summary = el("p", undefined, "audit-summary");
          if (!result.findings.length && !ds.timeIssues) {
            summary.classList.add("ok");
            summary.textContent = scopeText;
            body.append(summary);
            return;
          }
          summary.textContent = scopeText;
          const filters = el("div", undefined, "filter-pills");
          for (const [id, label] of [["all", "전체"], ["screen", "화면 검사"], ["data", "데이터 확인"], ["fix", "고쳐야 함"], ["warn", "확인"]]) {
            const btn = button(label, () => { filter = id; drawList(); });
            btn.setAttribute("aria-pressed", String(filter === id));
            filters.append(btn);
          }
          const shown = result.findings.filter(item =>
            filter === "all" ? true :
            filter === "screen" ? !DATA_RULES.has(item.rule) :
            filter === "data" ? DATA_RULES.has(item.rule) :
            filter === "fix" ? item.level === "고쳐야 함" :
            item.level !== "고쳐야 함"
          );
          const list = el("div", undefined, "audit-list");
          for (const item of shown) {
            const isFix = item.level === "고쳐야 함";
            const target = item.part_id ? partById(item.part_id) : null;
            const badge = el("span", isFix ? "고쳐야 함" : "확인", "badge " + (isFix ? "fix" : "warn"));
            const info = el("div", undefined, "audit-text");
            info.append(
              el("strong", item.part + " · " + item.slot + " (" + (DATA_RULES.has(item.rule) ? "데이터" : item.engine === "rendered" ? "화면" : "정적") + ")"),
              el("span", item.message)
            );
            if (item.rule === "stale" && item.part_id && resolveStale) {
              const rowWrap = el("div", undefined, "audit-row static audit-mismatch");
              const resActions = el("div", undefined, "audit-resolve");
              for (const [label, keep] of [["그대로 두기", true], ["문구 지우기", false]]) {
                resActions.append(button(label, async () => {
                  await resolveStale(item.part_id, keep);
                  await loadAudit();
                }));
              }
              rowWrap.append(badge, info, resActions);
              list.append(rowWrap);
            } else if (item.rule === "mismatch" && item.part_id && resolveMismatch) {
              const rowWrap = el("div", undefined, "audit-row static audit-mismatch");
              const resActions = el("div", undefined, "audit-resolve");
              resActions.append(
                button("저장값으로 맞추기", async () => {
                  await resolveMismatch(item.part_id, "stored");
                  await loadAudit();
                }),
                button("표시값으로 저장", async () => {
                  await resolveMismatch(item.part_id, "display");
                  await loadAudit();
                }),
              );
              rowWrap.append(badge, info, resActions);
              list.append(rowWrap);
            } else if (target) {
              const row = button("", async () => {
                auditModal.close();
                target.scrollIntoView({block: "center"});
                await select(target);
              }, "audit-row");
              row.append(badge, info);
              list.append(row);
            } else {
              const row = el("div", undefined, "audit-row static");
              row.append(badge, info);
              list.append(row);
            }
          }
          if (!shown.length) list.append(el("p", "해당 조건의 항목이 없어요."));
          body.append(summary, filters, list);
        };
        drawList();
      } catch (error) {
        body.replaceChildren(el("p", error.message || "품질 검사를 실행하지 못했어요."));
      }
    }
  }

  // --- Visual 32-Part Component Library ---
  async function openLibrary(targetPartId) {
    if (!draft) return;
    closeAll();
    const allNodes = getNodes?.() || [];
    let anchor = targetPartId || getSelectedId?.() || allNodes[allNodes.length - 1]?.dataset.partId || null;
    const head = el("div", undefined, "modal-head");
    const title = el("strong", "부품 창고");
    const close = button("닫기", () => libraryModal.close());
    head.append(title, close);
    const body = el("div", undefined, "modal-body library-body");
    const controls = el("div", undefined, "library-controls");
    const search = el("input", undefined, "palette-input");
    search.type = "search";
    search.autocomplete = "off";
    search.placeholder = "부품 이름이나 쓰임새 검색 (예: 동그란 그래프)…";
    search.setAttribute("aria-label", "부품 창고 검색");
    const whereSeg = el("div", undefined, "seg");
    const afterBtn = button("선택 뒤", () => {
      anchor = getSelectedId?.() || allNodes[allNodes.length - 1]?.dataset.partId || null;
      afterBtn.setAttribute("aria-pressed", "true");
      bottomBtn.setAttribute("aria-pressed", "false");
    });
    const bottomBtn = button("맨 아래", () => {
      anchor = allNodes[allNodes.length - 1]?.dataset.partId || null;
      afterBtn.setAttribute("aria-pressed", "false");
      bottomBtn.setAttribute("aria-pressed", "true");
    });
    afterBtn.setAttribute("aria-pressed", String(Boolean(targetPartId || getSelectedId?.())));
    bottomBtn.setAttribute("aria-pressed", String(!targetPartId && !getSelectedId?.()));
    whereSeg.append(afterBtn, bottomBtn);
    controls.append(search, whereSeg);
    const modeTabs = el("div", undefined, "picker-tabs");
    const datasetsRow = el("div", undefined, "dataset-list");
    const cats = el("div", undefined, "filter-pills");
    const grid = el("div", undefined, "library-grid");
    body.append(controls, modeTabs, datasetsRow, cats, grid);
    libraryModal.replaceChildren(head, body);
    libraryModal.showModal();
    grid.append(el("p", "부품 창고를 불러오고 있어요…"));

    try {
      const lib = await api("library");
      const datasets = lib.datasets || [];
      let sourceMode = datasets.length ? "existing" : "sample";
      let selectedDs = datasets[0] || null;
      let activeCat = "all";
      const allEntries = Object.values(lib.catalog);

      const drawModeTabs = () => {
        modeTabs.replaceChildren();
        if (!datasets.length) return;
        const existBtn = button("이 시안의 데이터로 추가", () => {
          sourceMode = "existing";
          drawModeTabs();
          drawDatasets();
          drawCats();
          drawCards();
        });
        existBtn.setAttribute("aria-pressed", String(sourceMode === "existing"));
        const sampleBtn = button("예시 데이터로 추가", () => {
          sourceMode = "sample";
          drawModeTabs();
          drawDatasets();
          drawCats();
          drawCards();
        });
        sampleBtn.setAttribute("aria-pressed", String(sourceMode === "sample"));
        modeTabs.append(existBtn, sampleBtn);
      };

      const drawDatasets = () => {
        datasetsRow.replaceChildren();
        datasetsRow.hidden = sourceMode !== "existing" || !datasets.length;
        if (datasetsRow.hidden) return;
        for (const ds of datasets) {
          const chip = button("", () => {
            selectedDs = ds;
            drawDatasets();
            drawCards();
          }, "dataset-chip");
          chip.setAttribute("aria-pressed", String(selectedDs?.id === ds.id));
          chip.append(
            el("strong", ds.title),
            el("small", ds.summary || ds.unit || ds.shape),
            el("span", ds.source && !ds.sample ? (ds.user_modified ? "사용자 수정" : "공개 자료") : (ds.given && !ds.sample ? "받은 자료" : "예시"), "card-origin-badge")
          );
          datasetsRow.append(chip);
        }
      };

      const drawCats = () => {
        cats.replaceChildren();
        cats.hidden = sourceMode === "existing";
        if (cats.hidden) return;
        for (const [id, label] of [["all", "전체"], ...Object.entries(lib.categories || {})]) {
          const btn = button(label, () => { activeCat = id; drawCats(); drawCards(); });
          btn.setAttribute("aria-pressed", String(activeCat === id));
          cats.append(btn);
        }
      };

      const makeThumb = (variant, kindMeta, bindDataset = null) => {
        const card = button("", async () => {
          if (!anchor) {
            message("부품을 넣을 기준 위치가 없어요.");
            return;
          }
          libraryModal.close();
          const args = bindDataset
            ? {kind: kindMeta.kind, variant: variant.id, data_from: bindDataset.id}
            : {kind: kindMeta.kind, variant: variant.id};
          await insertPart?.(anchor, args);
        }, "library-card");
        const top = el("div", undefined, "library-card-head");
        top.append(el("strong", kindMeta.name), el("small", variant.name));
        card.append(top);
        const originLabel = bindDataset
          ? ((bindDataset.source || bindDataset.given) && !bindDataset.sample ? "실제 연결" : "시안 데이터")
          : "예시 데이터";
        card.append(el("span", originLabel, "card-origin-badge" + (bindDataset ? "" : " is-sample")));
        if (variant.when) card.append(el("span", variant.when, "library-when"));
        if (variant.html) {
          const preview = el("iframe", undefined, "library-frame");
          preview.title = kindMeta.name + " " + variant.name;
          preview.tabIndex = -1;
          preview.setAttribute("aria-hidden", "true");
          preview.setAttribute("sandbox", "allow-same-origin");
          preview.srcdoc = "<!doctype html><html lang='ko'><meta charset='utf-8'><meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\"><style>" +
            config.partsCSS + "\nbody{margin:2px;zoom:.56}.dm-part{grid-column:auto!important;min-height:0!important}</style>" + variant.html;
          card.append(preview);
        }
        return card;
      };

      let timer = null;
      let reqId = 0;
      const drawCards = async () => {
        const q = search.value.trim();
        const seq = ++reqId;
        grid.replaceChildren();
        if (q) {
          const found = await api("search", {query: q});
          if (seq !== reqId) return;
          if (!found.length) {
            grid.append(el("p", "맞는 부품을 찾지 못했어요. 다른 말로 찾아보세요."));
            return;
          }
          for (const item of found.slice(0, 18)) {
            const meta = lib.catalog[item.kind] || {kind: item.kind, name: item.term};
            grid.append(makeThumb(item, meta, null));
          }
          return;
        }
        if (sourceMode === "existing" && selectedDs) {
          const compat = selectedDs.compatible_kinds || [];
          if (!compat.length) {
            grid.append(el("p", "이 데이터와 맞는 부품을 찾지 못했어요."));
            return;
          }
          for (const kindId of compat) {
            const meta = lib.catalog[kindId];
            if (!meta) continue;
            let boundVar = meta.variants[0];
            try {
              const opts = await api("cross-variants", {id: selectedDs.id, kind: kindId});
              if (seq !== reqId) return;
              if (opts?.length) boundVar = opts[0];
            } catch {}
            if (boundVar) grid.append(makeThumb(boundVar, meta, selectedDs));
          }
          return;
        }
        const filtered = activeCat === "all" ? allEntries : allEntries.filter(k => k.category === activeCat);
        for (const meta of filtered) {
          const firstVar = meta.variants[0];
          if (firstVar) grid.append(makeThumb(firstVar, meta, null));
        }
      };

      search.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(() => drawCards().catch(e => message(e.message)), 160);
      });
      drawModeTabs();
      drawDatasets();
      drawCats();
      await drawCards();
      search.focus();
    } catch (error) {
      grid.replaceChildren(el("p", error.message || "부품 창고를 불러오지 못했어요."));
    }
  }

  // --- Spec & Clean HTML Export Modal ---
  function downloadText(filename, content, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([content], {type: mime});
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    // Not attached to the page: the editor cancels every click that passes through it.
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function openSpec() {
    if (!draft) return;
    closeAll();
    const head = el("div", undefined, "modal-head");
    const title = el("strong", "설계서·내보내기");
    const actions = el("div", undefined, "modal-actions");
    const copyBtn = button("마크다운 복사", async () => {
      if (!currentMarkdown) return;
      try {
        await navigator.clipboard.writeText(currentMarkdown);
      } catch {
        const temp = document.createElement("textarea");
        temp.value = currentMarkdown;
        document.body.append(temp);
        temp.select();
        document.execCommand("copy");
        temp.remove();
      }
      message("설계서를 복사했어요.");
    });
    copyBtn.disabled = true;
    const mdDl = button("설계서.md", () => downloadText("설계서.md", currentMarkdown, "text/markdown;charset=utf-8"));
    mdDl.prepend(createIcon("download", 13));
    mdDl.disabled = true;
    const htmlDl = button("깨끗한 HTML", async () => {
      const synced = await api("sync");
      downloadText((document.title || "시안") + ".html", synced.html, "text/html;charset=utf-8");
      message("편집기 코드가 없는 깨끗한 HTML을 저장했어요.");
    });
    htmlDl.prepend(createIcon("download", 13));
    let excludedIds = [];
    const liveDl = button("움직이는 HTML", async () => {
      try {
        const res = await api("export-interactive", {without: excludedIds});
        downloadText((document.title || "시안") + " (움직임).html", res.html, "text/html;charset=utf-8");
        message("필터가 움직이는 HTML을 저장했어요 (상태 " + res.state_count + "개 · " + (res.size_bytes / 1024).toFixed(1) + "KB).");
      } catch (err) {
        message(err.message || "움직이는 HTML을 만들지 못했어요.");
      }
    });
    liveDl.prepend(createIcon("download", 13));
    liveDl.disabled = true;
    const close = button("닫기", () => specModal.close());
    actions.append(copyBtn, mdDl, htmlDl, liveDl, close);
    head.append(title, actions);
    const body = el("div", undefined, "modal-body");
    body.append(el("p", "설계서를 불러오고 있어요…"));
    specModal.replaceChildren(head, body);
    specModal.showModal();
    let currentMarkdown = "";
    try {
      const [result, exportInfo] = await Promise.all([
        api("spec"),
        api("export-info", {without: excludedIds}).catch(() => ({can_export: false, reason: "움직이는 HTML 정보를 불러오지 못했어요.", controls: []})),
      ]);
      currentMarkdown = result.markdown || "";
      copyBtn.disabled = mdDl.disabled = !currentMarkdown;
      const exportBox = el("div", undefined, "spec-export-box");
      const updateExportUI = (info) => {
        liveDl.disabled = !info.can_export;
        liveDl.title = info.reason || "";
        exportBox.replaceChildren();
        const rowInfo = info.total_rows ? " · 원본 표 " + info.total_rows + "행이 파일에 들어가요" : "";
        const statusText = info.can_export
          ? "움직이는 HTML 준비됨 · 상태 " + info.state_count + "개" + (info.compact_time ? " (기간을 앞 절반/뒤 절반으로 줄였어요)" : "") + rowInfo
          : (info.reason || "연결된 필터가 없어요.") + rowInfo;
        exportBox.append(el("p", statusText, "data-hint"));
        if ((info.controls || []).length && (!info.can_export || info.excluded_ids?.length || info.raw_states > info.max_states)) {
          const list = el("div", undefined, "export-filters");
          for (const c of info.controls) {
            const lbl = el("label", c.name + " 제외 (전체로 고정)");
            const chk = el("input");
            chk.type = "checkbox";
            chk.checked = excludedIds.includes(c.id);
            chk.addEventListener("change", async () => {
              if (chk.checked) excludedIds = [...new Set([...excludedIds, c.id])];
              else excludedIds = excludedIds.filter(x => x !== c.id);
              const nextInfo = await api("export-info", {without: excludedIds});
              updateExportUI(nextInfo);
            });
            lbl.prepend(chk);
            list.append(lbl);
          }
          exportBox.append(list);
        }
      };
      updateExportUI(exportInfo);
      const s = result.summary || {};
      const d = result.diff || {};
      const pills = el("div", undefined, "spec-pills");
      for (const text of [
        "부품 " + s.parts + "개",
        s.columns + "열",
        s.layout,
        s.mood,
        s.density,
        d.steps ? "편집 " + d.steps + "단계" : "원본 상태",
        d.added ? "추가 +" + d.added : "",
        d.removed ? "삭제 -" + d.removed : "",
      ]) {
        if (text) pills.append(el("span", text, "spec-pill"));
      }
      const pre = el("pre", currentMarkdown, "spec-pre");
      const dataWarnings = (healthCache.findings || []).filter(f => ["mismatch", "stale", "shared", "mixed-sample"].includes(f.rule));
      const blocks = [];
      if (dataWarnings.length) {
        const warnBox = el("div", undefined, "spec-warn-box");
        warnBox.append(
          el("span", "데이터 불일치 또는 공개 자료+예시 데이터 혼합이 " + dataWarnings.length + "건 있어요. 내보내기 전에 확인해 주세요."),
          button("품질 검사 열기", () => openAudit("data"))
        );
        blocks.push(warnBox);
      }
      blocks.push(exportBox, pills, pre);
      body.replaceChildren(...blocks);
    } catch (error) {
      body.replaceChildren(el("p", error.message || "설계서를 만들지 못했어요."));
    }
  }

  // --- Quick Command & Part Palette (Ctrl+K) ---
  function openPalette() {
    closeAll();
    const head = el("div", undefined, "modal-head");
    const input = el("input", undefined, "palette-input");
    input.type = "search";
    input.autocomplete = "off";
    input.setAttribute("aria-label", "빠른 찾기 검색");
    input.placeholder = "부품 이름, 자리, 명령 검색…";
    const close = button("닫기", () => paletteModal.close());
    head.append(input, close);
    const list = el("div", undefined, "palette-list");
    list.setAttribute("role", "listbox");
    paletteModal.replaceChildren(head, list);
    paletteModal.showModal();

    const history = getHistory?.() || {undo: false, redo: false};
    const commands = [
      {kind: "명령", label: "추천 시안 열기", hint: "배치 제안", run: () => openIdeas?.()},
      {kind: "명령", label: "시안 믹스 열기", hint: "나란히 비교", run: () => openFirstMix?.()},
    ];
    if (draft) {
      commands.push(
        {kind: "명령", label: "부품 창고 열기", hint: "32종 시각 카드", run: () => openLibrary()},
        {kind: "명령", label: "실시간 품질 검사", hint: "정적+화면", run: () => openAudit()},
        {kind: "명령", label: "품질 자동 보정", hint: "이모지·간격·색", run: () => applyAutofix?.()},
        {kind: "명령", label: "격자 가이드 토글", hint: showGrid ? "끄기" : "켜기", run: () => toggleGrid()},
        {kind: "뷰포트", label: "뷰포트: 데스크톱", hint: "원본 폭", run: () => setViewport("full")},
        {kind: "뷰포트", label: "뷰포트: 태블릿 768px", hint: "중간 폭", run: () => setViewport("768")},
        {kind: "뷰포트", label: "뷰포트: 모바일 390px", hint: "좁은 폭", run: () => setViewport("390")},
      );
      if (config.hasTable) commands.push({kind: "명령", label: "원본 표 열기/닫기", hint: "하단 표 패널", run: () => toggleTable?.(wbTable)});
      if (config.theme) commands.push({kind: "명령", label: "설계서·내보내기", hint: "MD / HTML", run: () => openSpec()});
      if (history.undo) commands.push({kind: "명령", label: "실행 취소", hint: "Ctrl+Z", run: () => timeline?.("undo")});
      if (history.redo) commands.push({kind: "명령", label: "다시 실행", hint: "Ctrl+Y", run: () => timeline?.("redo")});
    }
    commands.push(
      {kind: "색상", label: "색상 미리보기: 밝게", hint: "원본 미변경", run: () => setScheme("light")},
      {kind: "색상", label: "색상 미리보기: 어둡게", hint: "원본 미변경", run: () => setScheme("dark")},
      {kind: "색상", label: "색상 미리보기: 자동", hint: "시스템 설정", run: () => setScheme("auto")},
    );
    const partsList = (getNodes?.() || []).map(node => ({
      kind: "부품",
      label: nameOf(node),
      hint: slotOf(node),
      run: async () => {
        node.scrollIntoView({block: "center"});
        await select(node);
      },
    }));
    const all = [...commands, ...partsList];
    let filtered = all;
    let activeIdx = 0;

    function render() {
      const q = input.value.trim().toLowerCase();
      filtered = q ? all.filter(item =>
        (item.label + " " + item.hint + " " + item.kind).toLowerCase().includes(q)) : all;
      activeIdx = Math.max(0, Math.min(activeIdx, Math.max(0, filtered.length - 1)));
      list.replaceChildren();
      if (!filtered.length) {
        list.append(el("p", "일치하는 부품이나 명령이 없어요."));
        return;
      }
      filtered.forEach((item, i) => {
        const row = button("", () => execute(item), "palette-item");
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", String(i === activeIdx));
        row.append(el("small", item.kind), el("span", item.label), el("em", item.hint));
        list.append(row);
      });
      list.querySelector('[aria-selected="true"]')?.scrollIntoView({block: "nearest"});
    }

    function execute(item) {
      if (!item) return;
      paletteModal.close();
      Promise.resolve(item.run()).catch(error => message(error.message));
    }

    input.addEventListener("input", () => { activeIdx = 0; render(); });
    input.addEventListener("keydown", event => {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        activeIdx = Math.min(filtered.length - 1, activeIdx + 1);
        render();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        activeIdx = Math.max(0, activeIdx - 1);
        render();
      } else if (event.key === "Enter") {
        event.preventDefault();
        execute(filtered[activeIdx]);
      }
    });
    render();
    input.focus();
  }

  // --- Quick Utility Bar (inside Rail & Panel Overview) ---
  function renderQuickBar(container) {
    const bar = el("div", undefined, "quick-bar");
    const findBtn = button("빠른 찾기", () => openPalette());
    findBtn.setAttribute("aria-label", "빠른 찾기 (Ctrl+K)");
    bar.append(findBtn);
    if (draft) {
      bar.append(button("부품 창고", () => openLibrary()));
      bar.append(button("품질 검사", () => openAudit()));
      if (config.hasTable) {
        const qTable = button(tableBadgeText, () => toggleTable?.(qTable), "quick-table-btn");
        bar.append(qTable);
      }
      if (config.theme) bar.append(button("설계서", () => openSpec()));
    }
    const schemeBtn = button("색상: " + SCHEME_LABELS[scheme], () => cycleScheme(), "scheme-cycle");
    schemeBtn.setAttribute("aria-label", "색상 미리보기 전환 (현재 " + SCHEME_LABELS[scheme] + ")");
    bar.append(schemeBtn);
    container.append(bar);
    return bar;
  }

  // --- 6-Palette Theme Mood & Density Picker ---
  function renderThemeSection(container) {
    const theme = config.theme;
    if (!draft || !theme) return null;
    const box = el("section", undefined, "theme-box");
    box.append(el("h3", "화면 분위기·간격"));
    const moods = el("div", undefined, "theme-row");
    for (const item of theme.moods) {
      const btn = button(item.label, () => applyTheme({mood: item.id, density: theme.density}));
      btn.setAttribute("aria-pressed", String(item.id === theme.mood));
      const dot = el("span", undefined, "swatch");
      dot.style.background = item.accent;
      btn.prepend(dot);
      moods.append(btn);
    }
    const densities = el("div", undefined, "theme-row");
    for (const item of theme.densities) {
      const btn = button(item.label, () => applyTheme({mood: theme.mood, density: item.id}));
      btn.setAttribute("aria-pressed", String(item.id === theme.density));
      densities.append(btn);
    }
    box.append(moods, densities);
    container.append(box);
    return box;
  }

  applySchemeStyle();
  applyViewportStyle();
  if (draft) setTimeout(refreshHealth, 120);

  return {
    contrastReport,
    setScheme,
    getScheme: () => scheme,
    setViewport,
    getViewport: () => viewport,
    toggleGrid,
    paintGrid,
    syncToolbar,
    setTableBadge,
    syncEnabled,
    refreshHealth,
    openAudit,
    openLibrary,
    openSpec,
    openPalette,
    renderQuickBar,
    renderThemeSection,
    isOpen,
    closeAll,
  };
}
