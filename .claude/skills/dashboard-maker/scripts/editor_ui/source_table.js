// Collapsible bottom source table drawer with inline editing, undo-edit markers, and trace highlighting.
function createSourceTable({
  config, editor, el, button, api, onRebind, onOpenChange, onTraceBadge,
  getSelectedId, message, isFilterActive
}) {
  const PAGE_SIZE = 100;
  const drawer = el("section", undefined, "source-drawer");
  drawer.setAttribute("aria-label", "원본 표");
  drawer.hidden = true;
  editor.append(drawer);

  let data = null;        // {tables, edits, formulas, filterable}
  let activeTable = null;
  let shownRows = PAGE_SIZE;
  let activeTrace = null; // {table, rows, cell, formula}
  let editingCell = null; // {table, row, col, colIdx, colDef, original, input, errorEl, td}
  let openerBtn = null;
  let focusCoord = {row: 0, col: 0};
  let pendingFocusCell = null; // {table, row, colIdx}
  let saveQueue = [];
  let saving = false;
  let loadSeq = 0;
  let pointerHeld = false;
  let renderPending = false;
  let commitPending = false;
  const pendingSaves = new Map();
  const failedCells = new Map();
  let saveSeq = 0;

  const cellKeyOf = (table, row, col) => table + "|" + row + "|" + col;

  function releasePointer() {
    if (!pointerHeld) return;
    pointerHeld = false;
    if (renderPending || commitPending) {
      // Runs after the click, whose own handler commits the open cell first.
      setTimeout(() => {
        if (pointerHeld) return;
        if (commitPending) {
          commitPending = false;
          if (editingCell && editingCell.input.getRootNode().activeElement !== editingCell.input) commitEdit({restoreFocus: false});
        }
        if (renderPending) {
          renderPending = false;
          if (!drawer.hidden) render();
        }
      }, 0);
    }
  }
  drawer.addEventListener("pointerdown", () => { pointerHeld = true; }, true);
  window.addEventListener("pointerup", releasePointer, true);
  window.addEventListener("pointercancel", releasePointer, true);
  // The page editor stops pointerup over a part, but mouseup still arrives.
  window.addEventListener("mouseup", releasePointer, true);
  window.addEventListener("blur", releasePointer);

  function fmtVal(val) {
    if (val === null || val === undefined) return "값 없음";
    if (typeof val === "number") return Number.isFinite(val) ? val.toLocaleString("ko-KR", {maximumFractionDigits: 6}) : String(val);
    return String(val);
  }

  function editLookup() {
    const map = new Map();
    for (const item of data?.edits || []) {
      map.set(item.table + "|" + item.row + "|" + item.col, item);
    }
    return map;
  }

  function updateBadge() {
    if (!config.hasTable) {
      onTraceBadge?.("");
      return;
    }
    if (!drawer.hidden) {
      onTraceBadge?.("원본 표");
      return;
    }
    const count = activeTrace?.rows?.length || 0;
    onTraceBadge?.(count ? "원본 표 · " + count + "행 사용" : "원본 표");
  }

  function parseInputValue(col, raw) {
    const trimmed = String(raw ?? "").trim();
    if (trimmed === "") return {ok: true, value: null};
    if (col.type === "number") {
      return parseStrictNumber(trimmed);
    }
    if (trimmed.length > 100) {
      return {ok: false, error: "100자 이내로 입력해 주세요."};
    }
    return {ok: true, value: trimmed};
  }

  function findCell(tableKey, rowIdx, colKey) {
    return drawer.querySelector(
      'td[data-table="' + CSS.escape(tableKey) + '"][data-row="' + rowIdx + '"][data-col="' + CSS.escape(colKey) + '"]'
    );
  }

  function mountEditInput(td, tableKey, rowIdx, colDef, originalVal, opts = {}) {
    const {
      initialValue,
      selectAll = true,
      selStart = null,
      selEnd = null,
      errorText = "",
      focus = true,
    } = opts;
    const colIdx = Number(td.dataset.colIdx);
    const wrap = el("div", undefined, "st-edit-wrap");
    const inp = el("input", undefined, "st-input");
    inp.type = "text";
    inp.autocomplete = "off";
    inp.setAttribute("aria-label", (rowIdx + 1) + "행 " + colDef.name + " 값");
    inp.value = initialValue !== undefined ? initialValue : (originalVal === null || originalVal === undefined ? "" : String(originalVal));
    inp.placeholder = "비움=결측";
    const err = el("span", errorText, "st-err");
    err.setAttribute("role", "alert");
    err.hidden = !errorText;
    if (errorText) inp.setAttribute("aria-invalid", "true");
    wrap.append(inp, err);
    td.replaceChildren(wrap);
    editingCell = {table: tableKey, row: rowIdx, col: colDef.key, colIdx, colDef, original: originalVal, input: inp, errorEl: err, td};
    inp.addEventListener("keydown", e => {
      if (e.key === "Enter") {
        e.preventDefault();
        e.stopPropagation();
        commitEdit({restoreFocus: true});
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        cancelEdit(true);
      }
    });
    inp.addEventListener("input", () => {
      if (editingCell?.input === inp) {
        err.hidden = true;
        inp.removeAttribute("aria-invalid");
      }
    });
    inp.addEventListener("blur", () => {
      // Delay slightly so Escape/revert button clicks win cleanly.
      setTimeout(() => {
        if (editingCell && editingCell.input === inp) {
          // Saving adds notes that move the drawer, so wait until the press ends.
          if (pointerHeld) { commitPending = true; return; }
          commitEdit({restoreFocus: false});
        }
      }, 0);
    });
    if (focus) {
      inp.focus();
      if (selectAll) {
        inp.select();
      } else if (typeof selStart === "number" && typeof selEnd === "number") {
        try { inp.setSelectionRange(selStart, selEnd); } catch {}
      }
    }
    return inp;
  }

  function restoreCellDisplay(td, val, tableKey, rowIdx, colKey) {
    if (!td?.isConnected) return;
    const key = cellKeyOf(tableKey, rowIdx, colKey);
    const failInfo = failedCells.get(key);
    const pendingInfo = pendingSaves.get(key);
    td.classList.remove("st-edited", "st-failed", "st-saving");
    if (failInfo) {
      const rawText = String(failInfo.rawValue ?? "").trim();
      td.classList.add("st-failed");
      td.classList.toggle("st-null", rawText === "");
      const valueSpan = el("span", rawText === "" ? "값 없음" : failInfo.rawValue, "st-val");
      const errSpan = el("span", "저장 안 됨 · " + failInfo.error, "st-err");
      errSpan.setAttribute("role", "alert");
      td.replaceChildren(valueSpan, errSpan);
      return;
    }
    if (pendingInfo) {
      td.classList.add("st-saving");
      td.classList.toggle("st-null", pendingInfo.value === null || pendingInfo.value === undefined);
      const valueSpan = el("span", fmtVal(pendingInfo.value), "st-val");
      td.replaceChildren(valueSpan, el("small", "저장 중…", "st-saving-note"));
      return;
    }
    td.classList.toggle("st-null", val === null || val === undefined);
    const valueSpan = el("span", fmtVal(val), "st-val");
    td.replaceChildren(valueSpan);
    const editInfo = editLookup().get(key);
    if (editInfo) {
      td.classList.add("st-edited");
      const mark = el("span", undefined, "st-edit-mark");
      mark.append(el("small", "수정됨 · 원래 " + fmtVal(editInfo.from)));
      const revertBtn = button("되돌리기", async () => {
        if (editingCell && !commitEdit({restoreFocus: false})) return;
        if (isFilterActive?.()) {
          message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요.");
          return;
        }
        await onRebind([{table: tableKey, row: rowIdx, col: colKey, value: editInfo.from}], getSelectedId?.());
      }, "st-revert");
      revertBtn.addEventListener("click", e => e.stopPropagation());
      mark.append(revertBtn);
      td.append(mark);
    }
  }

  function cancelEdit(restoreFocus = true) {
    if (!editingCell) return;
    const {table, row, col, colIdx, td, original} = editingCell;
    editingCell = null;
    failedCells.delete(cellKeyOf(table, row, col));
    if (td?.isConnected) {
      restoreCellDisplay(td, original, table, row, col);
      if (restoreFocus) focusGridCell(row, colIdx);
    }
  }

  async function flushSaveQueue() {
    if (saving) return;
    saving = true;
    try {
      while (saveQueue.length) {
        const job = saveQueue.shift();
        const key = cellKeyOf(job.table, job.row, job.col);
        try {
          await onRebind([{table: job.table, row: job.row, col: job.col, value: job.value}], job.selectedId);
          if (pendingSaves.get(key)?.id === job.id) pendingSaves.delete(key);
          failedCells.delete(key);
          if (!drawer.hidden && activeTable === job.table) {
            const targetTd = findCell(job.table, job.row, job.col);
            if (targetTd && (!editingCell || editingCell.td !== targetTd)) {
              restoreCellDisplay(targetTd, job.value, job.table, job.row, job.col);
            }
          }
        } catch (error) {
          if (pendingSaves.get(key)?.id === job.id) pendingSaves.delete(key);
          const errMsg = error?.message || "표를 고치지 못했어요.";
          failedCells.set(key, {
            table: job.table,
            row: job.row,
            col: job.col,
            colDef: job.colDef,
            rawValue: job.rawValue,
            original: job.original,
            error: errMsg,
          });
          message(errMsg);
          if (!drawer.hidden && activeTable === job.table) {
            const targetTd = findCell(job.table, job.row, job.col);
            if (!editingCell && targetTd) {
              mountEditInput(targetTd, job.table, job.row, job.colDef, job.original, {
                initialValue: job.rawValue,
                selectAll: false,
                errorText: errMsg,
                focus: true,
              });
            } else if (editingCell && targetTd && editingCell.td !== targetTd) {
              restoreCellDisplay(targetTd, job.original, job.table, job.row, job.col);
            }
          }
        }
      }
    } finally {
      saving = false;
    }
    if (!pointerHeld && !editingCell && pendingFocusCell && pendingFocusCell.table === activeTable) {
      const {row, colIdx} = pendingFocusCell;
      pendingFocusCell = null;
      focusGridCell(row, colIdx);
    }
  }

  function commitEdit({restoreFocus = false} = {}) {
    if (!editingCell) return true;
    const current = editingCell;
    const {table, row, colIdx, colDef, original, input, errorEl, td} = current;
    if (isFilterActive?.()) {
      cancelEdit(true);
      message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요.");
      return true;
    }
    const rawValue = input.value;
    const parsed = parseInputValue(colDef, rawValue);
    if (!parsed.ok) {
      errorEl.textContent = parsed.error;
      errorEl.hidden = false;
      input.setAttribute("aria-invalid", "true");
      input.focus();
      // Keep the user's input intact and block moving to another cell until fixed or escaped.
      return false;
    }
    errorEl.hidden = true;
    input.removeAttribute("aria-invalid");
    editingCell = null;
    const key = cellKeyOf(table, row, colDef.key);
    failedCells.delete(key);
    // While a save is in flight, compare against the pending value being written so Enter without edits is a no-op,
    // while explicitly typing back the old value still enqueues a new save.
    const pending = pendingSaves.get(key);
    const unchanged = pending
      ? (parsed.value === pending.value || (parsed.value === null && (pending.value === null || pending.value === undefined)))
      : (parsed.value === original || (parsed.value === null && (original === null || original === undefined)));
    if (unchanged) {
      restoreCellDisplay(td, pending ? pending.value : original, table, row, colDef.key);
      if (restoreFocus) focusGridCell(row, colIdx);
      return true;
    }
    const jobId = ++saveSeq;
    pendingSaves.set(key, {id: jobId, value: parsed.value, rawValue});
    // Optimistically reflect the committed value while queued save runs so next click never loses it.
    restoreCellDisplay(td, parsed.value, table, row, colDef.key);
    if (restoreFocus) {
      pendingFocusCell = {table, row, colIdx};
      focusGridCell(row, colIdx);
    }
    saveQueue.push({
      id: jobId,
      table,
      row,
      col: colDef.key,
      colIdx,
      colDef,
      value: parsed.value,
      rawValue,
      original,
      selectedId: getSelectedId?.(),
    });
    flushSaveQueue();
    return true;
  }

  function startEdit(td, tableKey, rowIdx, colDef, rawVal) {
    if (isFilterActive?.()) {
      message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요.");
      return;
    }
    if (editingCell && editingCell.td === td) return;
    if (editingCell) {
      const ok = commitEdit({restoreFocus: false});
      if (!ok) return;
    }
    pendingFocusCell = null;
    const cellKey = cellKeyOf(tableKey, rowIdx, colDef.key);
    const failInfo = failedCells.get(cellKey);
    if (failInfo) {
      mountEditInput(td, tableKey, rowIdx, colDef, rawVal, {
        initialValue: failInfo.rawValue,
        selectAll: true,
        errorText: failInfo.error,
        focus: true,
      });
      return;
    }
    const pendingInfo = pendingSaves.get(cellKey);
    if (pendingInfo) {
      mountEditInput(td, tableKey, rowIdx, colDef, rawVal, {
        initialValue: pendingInfo.rawValue,
        selectAll: true,
        focus: true,
      });
      return;
    }
    mountEditInput(td, tableKey, rowIdx, colDef, rawVal, {selectAll: true, focus: true});
  }

  function focusGridCell(row, col) {
    const tableObj = data?.tables?.[activeTable];
    if (!tableObj) return;
    const maxRow = Math.min(shownRows, tableObj.rows.length) - 1;
    const maxCol = tableObj.columns.length - 1;
    if (maxRow < 0 || maxCol < 0) return;
    const r = Math.max(0, Math.min(maxRow, row));
    const c = Math.max(0, Math.min(maxCol, col));
    focusCoord = {row: r, col: c};
    for (const old of drawer.querySelectorAll('td[tabindex="0"]')) old.tabIndex = -1;
    const target = drawer.querySelector('td[data-row="' + r + '"][data-col-idx="' + c + '"]');
    if (target) {
      target.tabIndex = 0;
      target.focus();
      target.scrollIntoView({block: "nearest", inline: "nearest"});
    }
  }

  function render() {
    if (drawer.hidden) return;
    if (pointerHeld) {
      renderPending = true;
      return;
    }
    renderPending = false;
    const oldScroll = drawer.querySelector(".st-scroll");
    const oldScrollTop = oldScroll?.scrollTop || 0;
    const oldScrollLeft = oldScroll?.scrollLeft || 0;
    const rootActive = drawer.getRootNode()?.activeElement;
    let editSnap = null;
    if (editingCell) {
      editSnap = {
        table: editingCell.table,
        row: editingCell.row,
        col: editingCell.col,
        colDef: editingCell.colDef,
        original: editingCell.original,
        value: editingCell.input.value,
        selStart: editingCell.input.selectionStart,
        selEnd: editingCell.input.selectionEnd,
        errorText: editingCell.errorEl.hidden ? "" : editingCell.errorEl.textContent,
        hadFocus: rootActive === editingCell.input,
      };
      // Clear before replacing children so detached input blur does not trigger a phantom commit.
      editingCell = null;
    }
    const hadCellFocus = !editSnap && Boolean(rootActive?.matches?.("td.st-cell") && drawer.contains(rootActive));
    drawer.replaceChildren();
    const head = el("div", undefined, "st-head");
    const titleGroup = el("div", undefined, "st-title-group");
    titleGroup.append(el("strong", "원본 표"));
    const tableKeys = Object.keys(data?.tables || {});
    if (!tableKeys.length) {
      head.append(titleGroup, button("닫기", close));
      drawer.append(head, el("p", "원본 표를 불러오지 못했어요.", "st-empty"));
      return;
    }
    if (!activeTable || !data.tables[activeTable]) activeTable = tableKeys[0];
    if (tableKeys.length > 1) {
      const tabs = el("div", undefined, "st-tabs");
      tabs.setAttribute("role", "tablist");
      for (const key of tableKeys) {
        const t = data.tables[key];
        const tab = button(t.name, () => {
          if (key === activeTable) return;
          if (editingCell && !commitEdit({restoreFocus: false})) return;
          activeTable = key;
          shownRows = PAGE_SIZE;
          focusCoord = {row: 0, col: 0};
          render();
        }, "st-tab");
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-selected", String(key === activeTable));
        tab.setAttribute("aria-pressed", String(key === activeTable));
        tabs.append(tab);
      }
      titleGroup.append(tabs);
    }
    const tableObj = data.tables[activeTable];
    const metaText = tableObj.name + " · " + tableObj.grain + " · " + tableObj.asof;
    titleGroup.append(el("span", metaText, "st-meta"));
    const closeBtn = button("닫기", close, "st-close");
    head.append(titleGroup, closeBtn);
    drawer.append(head);

    if (activeTrace?.table === activeTable && activeTrace.rows?.length) {
      const traceBar = el("div", undefined, "st-trace-bar");
      traceBar.textContent = "사용한 행: " + activeTrace.rows.map(r => (r + 1) + "행").slice(0, 12).join(", ") +
        (activeTrace.rows.length > 12 ? " 외 " + (activeTrace.rows.length - 12) + "개" : "") +
        (activeTrace.formula ? " · " + activeTrace.formula : "");
      drawer.append(traceBar);
    }

    const scroll = el("div", undefined, "st-scroll");
    const tbl = el("table", undefined, "st-grid");
    tbl.setAttribute("role", "grid");
    tbl.setAttribute("aria-label", tableObj.name + " 원본 표");
    const thead = el("thead");
    const hrow = el("tr");
    const rowTh = el("th", "#");
    rowTh.scope = "col";
    hrow.append(rowTh);
    for (const colDef of tableObj.columns) {
      const th = el("th");
      th.scope = "col";
      let label = colDef.name;
      if (colDef.unit) label += " (" + colDef.unit + ")";
      if (colDef.limits) label += " [" + colDef.limits.lower + "~" + colDef.limits.upper + "]";
      th.textContent = label;
      hrow.append(th);
    }
    thead.append(hrow);
    tbl.append(thead);

    const tbody = el("tbody");
    const edits = editLookup();
    const tracedRows = new Set(activeTrace?.table === activeTable ? (activeTrace.rows || []) : []);
    const tracedCell = activeTrace?.table === activeTable ? activeTrace.cell : null;
    const limit = Math.min(shownRows, tableObj.rows.length);

    let firstTracedEl = null;
    for (let r = 0; r < limit; r++) {
      const tr = el("tr");
      const isTraced = tracedRows.has(r);
      if (isTraced) {
        tr.classList.add("st-traced");
        tr.setAttribute("aria-current", "true");
        if (!firstTracedEl) firstTracedEl = tr;
      }
      const numTh = el("th", String(r + 1));
      numTh.scope = "row";
      if (isTraced) {
        numTh.append(
          el("span", "사용", "st-badge"),
          el("span", " 선택한 부품 계산에 사용된 행", "sr-only"),
        );
      }
      tr.append(numTh);

      tableObj.columns.forEach((colDef, cIdx) => {
        const val = tableObj.rows[r][cIdx];
        const td = el("td", undefined, "st-cell");
        td.setAttribute("role", "gridcell");
        td.dataset.table = activeTable;
        td.dataset.row = String(r);
        td.dataset.col = colDef.key;
        td.dataset.colIdx = String(cIdx);
        td.tabIndex = (r === focusCoord.row && cIdx === focusCoord.col) ? 0 : -1;
        if (colDef.type === "number") td.classList.add("st-num");
        if (val === null || val === undefined) td.classList.add("st-null");
        if (tracedCell && tracedCell.row === r && tracedCell.col === colDef.key) {
          td.classList.add("st-traced-cell");
        }
        const cellKey = cellKeyOf(activeTable, r, colDef.key);
        const failInfo = failedCells.get(cellKey);
        const pendingInfo = pendingSaves.get(cellKey);
        if (failInfo) {
          const rawText = String(failInfo.rawValue ?? "").trim();
          td.classList.add("st-failed");
          td.classList.toggle("st-null", rawText === "");
          const valueSpan = el("span", rawText === "" ? "값 없음" : failInfo.rawValue, "st-val");
          const errSpan = el("span", "저장 안 됨 · " + failInfo.error, "st-err");
          errSpan.setAttribute("role", "alert");
          td.append(valueSpan, errSpan);
        } else if (pendingInfo) {
          td.classList.add("st-saving");
          td.classList.toggle("st-null", pendingInfo.value === null || pendingInfo.value === undefined);
          td.append(el("span", fmtVal(pendingInfo.value), "st-val"), el("small", "저장 중…", "st-saving-note"));
        } else {
          const valueSpan = el("span", fmtVal(val), "st-val");
          td.append(valueSpan);
          const editInfo = edits.get(cellKey);
          if (editInfo) {
            td.classList.add("st-edited");
            const mark = el("span", undefined, "st-edit-mark");
            mark.append(el("small", "수정됨 · 원래 " + fmtVal(editInfo.from)));
            const revertBtn = button("되돌리기", async () => {
              if (editingCell && !commitEdit({restoreFocus: false})) return;
              if (isFilterActive?.()) {
                message("필터를 보는 중에는 편집할 수 없어요. 필터를 먼저 꺼 주세요.");
                return;
              }
              await onRebind([{table: activeTable, row: r, col: colDef.key, value: editInfo.from}], getSelectedId?.());
            }, "st-revert");
            revertBtn.addEventListener("click", e => e.stopPropagation());
            mark.append(revertBtn);
            td.append(mark);
          }
        }
        td.addEventListener("click", () => {
          focusCoord = {row: r, col: cIdx};
          startEdit(td, activeTable, r, colDef, val);
        });
        td.addEventListener("keydown", e => {
          if (editingCell) return;
          if (e.key === "Enter" || e.key === "F2") {
            e.preventDefault();
            e.stopPropagation();
            startEdit(td, activeTable, r, colDef, val);
          } else if (e.key === "ArrowDown") {
            e.preventDefault(); e.stopPropagation(); pendingFocusCell = null; focusGridCell(r + 1, cIdx);
          } else if (e.key === "ArrowUp") {
            e.preventDefault(); e.stopPropagation(); pendingFocusCell = null; focusGridCell(r - 1, cIdx);
          } else if (e.key === "ArrowRight") {
            e.preventDefault(); e.stopPropagation(); pendingFocusCell = null; focusGridCell(r, cIdx + 1);
          } else if (e.key === "ArrowLeft") {
            e.preventDefault(); e.stopPropagation(); pendingFocusCell = null; focusGridCell(r, cIdx - 1);
          }
        });
        tr.append(td);
      });
      tbody.append(tr);
    }
    tbl.append(tbody);
    scroll.append(tbl);
    if (tableObj.rows.length > limit) {
      const more = button("더 보기 (" + limit + "/" + tableObj.rows.length + "행)", () => {
        shownRows = Math.min(tableObj.rows.length, shownRows + PAGE_SIZE);
        render();
      }, "st-more");
      scroll.append(more);
    }
    drawer.append(scroll);
    scroll.scrollTop = oldScrollTop;
    scroll.scrollLeft = oldScrollLeft;
    if (editSnap && editSnap.table === activeTable) {
      const targetTd = findCell(editSnap.table, editSnap.row, editSnap.col);
      if (targetTd) {
        const freshRow = tableObj.rows[editSnap.row];
        const freshIdx = tableObj.columns.findIndex(c => c.key === editSnap.col);
        const freshOrig = freshRow && freshIdx >= 0 ? freshRow[freshIdx] : editSnap.original;
        mountEditInput(targetTd, editSnap.table, editSnap.row, editSnap.colDef, freshOrig, {
          initialValue: editSnap.value,
          selectAll: false,
          selStart: editSnap.selStart,
          selEnd: editSnap.selEnd,
          errorText: editSnap.errorText,
          focus: editSnap.hadFocus,
        });
      }
    } else if (pendingFocusCell && pendingFocusCell.table === activeTable) {
      const {row, colIdx} = pendingFocusCell;
      focusGridCell(row, colIdx);
      if (!saving && !saveQueue.length) pendingFocusCell = null;
    } else if (hadCellFocus) {
      focusGridCell(focusCoord.row, focusCoord.col);
    } else if (firstTracedEl) {
      requestAnimationFrame(() => firstTracedEl.scrollIntoView({block: "nearest"}));
    }
  }

  drawer.addEventListener("keydown", e => {
    if (e.key === "Escape" && !editingCell) {
      e.preventDefault();
      e.stopPropagation();
      close();
    }
  });

  async function reload() {
    if (!config.hasTable) {
      data = null;
      if (!drawer.hidden) close({force: true});
      updateBadge();
      return null;
    }
    const seq = ++loadSeq;
    try {
      const fresh = await api("table");
      if (seq !== loadSeq) return null;
      data = fresh;
      if (!drawer.hidden) render();
      updateBadge();
      return fresh;
    } catch {
      return null;
    }
  }

  async function open(triggerEl) {
    if (!config.hasTable) return;
    if (triggerEl) openerBtn = triggerEl;
    drawer.hidden = false;
    editor.classList.add("has-drawer");
    onOpenChange?.(true);
    if (!data) await reload();
    if (activeTrace?.table && data?.tables?.[activeTrace.table]) {
      activeTable = activeTrace.table;
      const maxTraced = Math.max(...(activeTrace.rows || [0]));
      if (maxTraced + 1 > shownRows) shownRows = Math.ceil((maxTraced + 1) / PAGE_SIZE) * PAGE_SIZE;
    }
    render();
    updateBadge();
    requestAnimationFrame(() => {
      const firstCell = drawer.querySelector('td[tabindex="0"]');
      if (firstCell) firstCell.focus();
      else drawer.querySelector(".st-close")?.focus();
    });
  }

  function close({force = false} = {}) {
    if (!force && editingCell) {
      const ok = commitEdit({restoreFocus: false});
      if (!ok) return false;
    }
    editingCell = null;
    pendingFocusCell = null;
    renderPending = false;
    drawer.hidden = true;
    editor.classList.remove("has-drawer");
    onOpenChange?.(false);
    updateBadge();
    openerBtn?.focus?.();
    return true;
  }

  function toggle(triggerEl) {
    if (drawer.hidden) return open(triggerEl);
    close();
  }

  function highlight(traceResult) {
    activeTrace = traceResult && traceResult.rows?.length ? traceResult : null;
    if (!drawer.hidden && activeTrace?.table && data?.tables?.[activeTrace.table]) {
      activeTable = activeTrace.table;
      const first = activeTrace.rows[0] ?? 0;
      if (first + 1 > shownRows) shownRows = Math.ceil((first + 1) / PAGE_SIZE) * PAGE_SIZE;
      render();
    } else if (!drawer.hidden) {
      render();
    }
    updateBadge();
  }

  function getFilterable() {
    return data?.filterable || null;
  }

  return {
    drawer,
    open,
    close,
    toggle,
    reload,
    highlight,
    getFilterable,
    isOpen: () => !drawer.hidden,
    hasActiveEdit: () => Boolean(editingCell),
    cancelEdit,
    syncVisibility: () => {
      if (!config.hasTable && !drawer.hidden) close({force: true});
      updateBadge();
    },
  };
}
