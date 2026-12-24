// Structured live data editor for dashboard-maker parts.
const STRICT_NUMBER_RE = /^[+-]?(?:(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?$/i;
const LEADING_ZERO_CODE_RE = /^[+-]?0\d/;

function parseStrictNumber(raw) {
  const trimmed = String(raw ?? "").trim();
  if (trimmed === "") return {ok: true, value: null};
  if (LEADING_ZERO_CODE_RE.test(trimmed) || !STRICT_NUMBER_RE.test(trimmed)) {
    return {ok: false, error: "숫자나 빈칸만 넣을 수 있어요."};
  }
  const num = Number(trimmed.replace(/,/g, ""));
  if (!Number.isFinite(num)) {
    return {ok: false, error: "숫자나 빈칸만 넣을 수 있어요."};
  }
  return {ok: true, value: num};
}

function resolveScalar(vals) {
  if (!vals || typeof vals !== "object") return null;
  if (Object.prototype.hasOwnProperty.call(vals, "value")) return vals.value;
  if (Array.isArray(vals.series)) {
    const valid = vals.series
      .map(item => (item && typeof item === "object" ? item.value : item))
      .filter(v => typeof v === "number" && Number.isFinite(v));
    return valid.length ? valid[valid.length - 1] : null;
  }
  return null;
}

function renderDataEditor({container, info, el, button, onApply, onNoChange, onFocusItem}) {
  if (!info || info.shape === "none" || !info.values) return;
  const shape = info.shape;
  const source = structuredClone ? structuredClone(info.values) : JSON.parse(JSON.stringify(info.values));
  const wrap = el("div", undefined, "data-editor");
  const parseNumOrNull = raw => {
    const res = parseStrictNumber(raw);
    return res.ok ? res.value : undefined;
  };
  const makeInput = (value, type = "text", label = "") => {
    const inp = el("input");
    inp.type = type;
    inp.autocomplete = "off";
    if (type === "number") inp.step = "any";
    inp.value = value === null || value === undefined ? "" : String(value);
    if (label) inp.setAttribute("aria-label", label);
    return inp;
  };
  const fieldRow = (label, inp) => {
    const row = el("label", label);
    row.append(inp);
    return row;
  };
  if (source.source && !source.fake) {
    wrap.append(el("p", "공개 자료 값을 수정하면 ‘공개 자료 기반 · 사용자 수정’으로 표시돼요.", "data-hint"));
  }

  let readValues = () => source;
  const err = el("p", "", "data-err");
  err.hidden = true;

  if (shape === "single") {
    const initVal = resolveScalar(source);
    const curVal = makeInput(initVal, "number", "현재 값");
    curVal.addEventListener("focus", () => onFocusItem?.(null));
    const targetVal = makeInput(source.target ?? "", "number", "목표 값");
    const unitVal = makeInput(source.unit ?? "", "text", "데이터 단위");
    const asofVal = makeInput(source.asof ?? "", "text", "기준 시각");
    wrap.append(
      fieldRow("현재 값", curVal),
      fieldRow("목표 값", targetVal),
      fieldRow("단위", unitVal),
      fieldRow("기준 시각", asofVal),
    );
    readValues = () => {
      const next = {...source};
      const v = parseNumOrNull(curVal.value);
      if (v === undefined) throw new Error("현재 값은 숫자로 입력해 주세요.");
      next.value = v;
      const t = parseNumOrNull(targetVal.value);
      if (t === undefined) throw new Error("목표 값은 숫자로 입력해 주세요.");
      if (t === null) delete next.target;
      else next.target = t;
      next.unit = unitVal.value.trim();
      if (asofVal.value.trim()) next.asof = asofVal.value.trim();
      else delete next.asof;
      return next;
    };
  } else if (shape === "series") {
    const isAlert = info.kindID === "alert-list";
    const unitVal = makeInput(source.unit ?? "", "text", "데이터 단위");
    wrap.append(fieldRow("단위", unitVal));
    const list = Array.isArray(source.series) ? source.series.map(item =>
      typeof item === "object" && item !== null ? {...item} : {label: "", value: item}
    ) : [];
    const table = el("div", undefined, "data-rows");
    const drawRows = () => {
      table.replaceChildren();
      list.forEach((row, i) => {
        const line = el("div", undefined, "data-row cols-3");
        const lInp = makeInput(row.label ?? "", "text", (i + 1) + "행 이름");
        lInp.placeholder = "이름";
        lInp.addEventListener("input", () => { row.label = lInp.value; });
        lInp.addEventListener("focus", () => onFocusItem?.(row.label));
        const vInp = makeInput(row.value ?? "", isAlert ? "text" : "number", (i + 1) + "행 값");
        vInp.placeholder = "비움=결측";
        vInp.addEventListener("input", () => { row.value = vInp.value; });
        vInp.addEventListener("focus", () => onFocusItem?.(row.label));
        const del = button("×", () => { list.splice(i, 1); drawRows(); }, "mini-del");
        del.setAttribute("aria-label", (i + 1) + "행 삭제");
        line.append(lInp, vInp, del);
        table.append(line);
      });
    };
    drawRows();
    const addBtn = button("+ 행 추가", () => {
      list.push({label: "새 항목", value: 0});
      drawRows();
    }, "mini-add");
    wrap.append(table, addBtn);
    readValues = () => {
      const next = {...source, unit: unitVal.value.trim()};
      next.series = list.map((row, idx) => {
        const raw = String(row.value ?? "").trim();
        if (isAlert && raw !== "" && !parseStrictNumber(raw).ok) {
          return {label: String(row.label ?? "").trim() || ("항목 " + (idx + 1)), value: raw};
        }
        const num = parseNumOrNull(raw);
        if (num === undefined) throw new Error((idx + 1) + "행 값은 숫자이거나 비워 둬야 해요.");
        return {label: String(row.label ?? "").trim(), value: num};
      });
      return next;
    };
  } else if (shape === "rows") {
    const unitVal = makeInput(source.unit ?? "", "text", "데이터 단위");
    wrap.append(fieldRow("단위", unitVal));
    const list = Array.isArray(source.rows) ? source.rows.map(r => ({...r})) : [];
    const hasSegments = list.length > 0 && list.every(r => r.segments && typeof r.segments === "object");
    const table = el("div", undefined, "data-rows");
    if (hasSegments) {
      const drawSegs = () => {
        table.replaceChildren();
        list.forEach((row, i) => {
          const card = el("div", undefined, "data-seg");
          const head = el("div", undefined, "data-row cols-2");
          const lInp = makeInput(row.label ?? "", "text", (i + 1) + "행 이름");
          lInp.addEventListener("input", () => { row.label = lInp.value; });
          const del = button("×", () => { list.splice(i, 1); drawSegs(); }, "mini-del");
          head.append(lInp, del);
          card.append(head);
          const segs = row.segments || {};
          for (const key of Object.keys(segs)) {
            const sRow = el("div", undefined, "data-row cols-2");
            const kLbl = el("span", key, "data-seg-key");
            const vInp = makeInput(segs[key] ?? "", "number", key + " 값");
            vInp.addEventListener("input", () => { segs[key] = vInp.value; });
            sRow.append(kLbl, vInp);
            card.append(sRow);
          }
          table.append(card);
        });
      };
      drawSegs();
      readValues = () => {
        const next = {...source, unit: unitVal.value.trim()};
        next.rows = list.map(row => {
          const segments = {};
          for (const [k, v] of Object.entries(row.segments || {})) {
            const num = parseNumOrNull(v);
            if (num === undefined) throw new Error(k + " 값은 숫자로 입력해 주세요.");
            segments[k] = num;
          }
          return {...row, label: String(row.label ?? "").trim(), segments};
        });
        return next;
      };
    } else {
      const drawRows = () => {
        table.replaceChildren();
        list.forEach((row, i) => {
          const line = el("div", undefined, "data-row cols-4");
          const lInp = makeInput(row.label ?? "", "text", (i + 1) + "행 이름");
          lInp.placeholder = "항목";
          lInp.addEventListener("input", () => { row.label = lInp.value; });
          const vInp = makeInput(row.value ?? "", "text", (i + 1) + "행 값");
          vInp.placeholder = "값";
          vInp.addEventListener("input", () => { row.value = vInp.value; });
          const dInp = makeInput(row.detail ?? "", "text", (i + 1) + "행 설명");
          dInp.placeholder = "설명";
          dInp.addEventListener("input", () => { row.detail = dInp.value; });
          const del = button("×", () => { list.splice(i, 1); drawRows(); }, "mini-del");
          line.append(lInp, vInp, dInp, del);
          table.append(line);
        });
      };
      drawRows();
      const addBtn = button("+ 행 추가", () => {
        list.push({label: "새 항목", value: "", detail: ""});
        drawRows();
      }, "mini-add");
      wrap.append(addBtn);
      readValues = () => ({
        ...source,
        unit: unitVal.value.trim(),
        rows: list.map(row => {
          const raw = String(row.value ?? "").trim();
          const num = parseNumOrNull(raw);
          return {
            label: String(row.label ?? "").trim(),
            value: num === undefined ? raw : num,
            detail: String(row.detail ?? "").trim(),
          };
        }),
      });
    }
    wrap.prepend(table);
  } else if (shape === "points") {
    const list = Array.isArray(source.points) ? source.points.map(p => ({...p})) : [];
    const table = el("div", undefined, "data-rows");
    const drawRows = () => {
      table.replaceChildren();
      list.forEach((pt, i) => {
        const line = el("div", undefined, "data-row cols-4");
        const lInp = makeInput(pt.label ?? "", "text", (i + 1) + "점 이름");
        lInp.placeholder = "이름";
        lInp.addEventListener("input", () => { pt.label = lInp.value; });
        lInp.addEventListener("focus", () => onFocusItem?.(i));
        const xInp = makeInput(pt.x ?? "", "number", (i + 1) + "점 X");
        xInp.addEventListener("input", () => { pt.x = xInp.value; });
        xInp.addEventListener("focus", () => onFocusItem?.(i));
        const yInp = makeInput(pt.y ?? "", "number", (i + 1) + "점 Y");
        yInp.addEventListener("input", () => { pt.y = yInp.value; });
        yInp.addEventListener("focus", () => onFocusItem?.(i));
        const del = button("×", () => { list.splice(i, 1); drawRows(); }, "mini-del");
        line.append(lInp, xInp, yInp, del);
        table.append(line);
      });
    };
    drawRows();
    wrap.append(table, button("+ 점 추가", () => {
      list.push({label: "새 점", x: 0, y: 0});
      drawRows();
    }, "mini-add"));
    readValues = () => ({
      ...source,
      points: list.map((pt, idx) => {
        const x = parseNumOrNull(pt.x), y = parseNumOrNull(pt.y);
        if (x === undefined || y === undefined) throw new Error((idx + 1) + "점 좌표는 숫자여야 해요.");
        return {label: String(pt.label ?? "").trim(), x, y};
      }),
    });
  } else if (shape === "events") {
    const list = Array.isArray(source.events) ? source.events.map(e => ({...e})) : [];
    const table = el("div", undefined, "data-rows");
    const drawRows = () => {
      table.replaceChildren();
      list.forEach((ev, i) => {
        const line = el("div", undefined, "data-row cols-4");
        const lInp = makeInput(ev.label ?? "", "text", (i + 1) + "구간 이름");
        lInp.addEventListener("input", () => { ev.label = lInp.value; });
        lInp.addEventListener("focus", () => onFocusItem?.(i));
        const sInp = makeInput(ev.start ?? "", "number", (i + 1) + "구간 시작");
        sInp.addEventListener("input", () => { ev.start = sInp.value; });
        sInp.addEventListener("focus", () => onFocusItem?.(i));
        const eInp = makeInput(ev.end ?? "", "number", (i + 1) + "구간 끝");
        eInp.addEventListener("input", () => { ev.end = eInp.value; });
        eInp.addEventListener("focus", () => onFocusItem?.(i));
        const del = button("×", () => { list.splice(i, 1); drawRows(); }, "mini-del");
        line.append(lInp, sInp, eInp, del);
        table.append(line);
      });
    };
    drawRows();
    wrap.append(table, button("+ 구간 추가", () => {
      list.push({label: "새 상태", start: 0, end: 1});
      drawRows();
    }, "mini-add"));
    readValues = () => ({
      ...source,
      events: list.map((ev, idx) => {
        const s = parseNumOrNull(ev.start), e = parseNumOrNull(ev.end);
        if (s === undefined || e === undefined) throw new Error((idx + 1) + "구간 값은 숫자여야 해요.");
        return {label: String(ev.label ?? "").trim(), start: s, end: e};
      }),
    });
  } else {
    return;
  }

  const normForCompare = vals => {
    const copy = {...vals};
    if (shape === "single") copy.value = resolveScalar(vals);
    return JSON.stringify(copy);
  };
  const initialKey = (() => {
    try { return normForCompare(readValues()); } catch { return ""; }
  })();

  const applyBtn = button("데이터 반영", async () => {
    err.hidden = true;
    try {
      const values = readValues();
      if (initialKey && normForCompare(values) === initialKey) {
        onNoChange?.();
        return;
      }
      await onApply({values});
    } catch (error) {
      err.textContent = error.message;
      err.hidden = false;
    }
  }, "accept data-apply");
  wrap.append(err, applyBtn);
  container.append(wrap);
}
